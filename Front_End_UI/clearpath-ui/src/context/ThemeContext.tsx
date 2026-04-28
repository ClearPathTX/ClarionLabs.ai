import React, { createContext, useContext, useEffect, useState } from 'react';

type Theme = 'light' | 'dark';

interface ThemeContextType {
  theme: Theme;
  toggleTheme: () => void;
}

const ThemeContext = createContext<ThemeContextType | undefined>(undefined);

export const ThemeProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [theme, setTheme] = useState<Theme>(() => {
    // Light mode is unlocked for the Mission Control dashboard surface only.
    // Inner pages still hardcode navy-* in ~127 files — see Epic 12 ticket
    // for the broader light-mode audit. The toggle persists per-user in
    // localStorage and defaults to dark for first-time visits so the demo
    // looks right out of the box.
    if (typeof localStorage !== 'undefined') {
      const stored = localStorage.getItem('theme');
      if (stored === 'light' || stored === 'dark') return stored;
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
