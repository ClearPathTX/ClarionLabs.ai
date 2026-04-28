import React, { createContext, useContext, useEffect, useState } from 'react';

type Theme = 'light' | 'dark';

interface ThemeContextType {
  theme: Theme;
  toggleTheme: () => void;
}

const ThemeContext = createContext<ThemeContextType | undefined>(undefined);

export const ThemeProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [theme, setTheme] = useState<Theme>(() => {
    // Light mode is intentionally disabled until the rest of the app is
    // themed for it (only ~2 of 266 files use Tailwind `dark:` pairing — the
    // other ~127 hardcode navy-* colors). Force dark and overwrite any
    // 'light' value that earlier builds may have persisted, so users who
    // toggled light mode aren't stranded after the rollback.
    if (typeof localStorage !== 'undefined') {
      localStorage.setItem('theme', 'dark');
    }
    return 'dark';
  });

  useEffect(() => {
    // Update document class and localStorage when theme changes
    const root = document.documentElement;
    const body = document.body;

    if (theme === 'dark') {
      root.classList.add('dark');
      // Clarion design-system tokens cascade off `.mode-dark`/`.mode-light`
      // on <body>. Keep both classes in sync so var(--accent), var(--canvas)
      // etc. resolve everywhere.
      body.classList.add('mode-dark');
      body.classList.remove('mode-light');
    } else {
      root.classList.remove('dark');
      body.classList.add('mode-light');
      body.classList.remove('mode-dark');
    }

    localStorage.setItem('theme', theme);
  }, [theme]);

  const toggleTheme = () => {
    setTheme(prevTheme => prevTheme === 'light' ? 'dark' : 'light');
  };

  return (
    <ThemeContext.Provider value={{ theme, toggleTheme }}>
      {children}
    </ThemeContext.Provider>
  );
};

export const useTheme = () => {
  const context = useContext(ThemeContext);
  if (context === undefined) {
    throw new Error('useTheme must be used within a ThemeProvider');
  }
  return context;
};
