import React, { createContext, useContext, useEffect, useState } from 'react';

type Theme = 'light' | 'dark';

interface ThemeContextType {
  theme: Theme;
  toggleTheme: () => void;
  /** Explicit setter — used by segmented Light/Dark controls where
   *  clicking the already-active option should be a no-op. */
  setTheme: (next: Theme) => void;
}

const ThemeContext = createContext<ThemeContextType | undefined>(undefined);

export const ThemeProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [theme, setTheme] = useState<Theme>(() => {
    // Theme is global across the entire app — dashboard, auth pages, and
    // every inner surface — and persists per-device in localStorage. Once
    // the user is authenticated, ThemeContext also syncs the choice to
    // their server profile so it follows them across devices (see the
    // useEffect below that PATCHes /auth/me on changes).
    //
    // First-time visitors land on light mode; the moon/sun toggle in the
    // McHeader and the profile dropdown lets them flip whenever they want.
    if (typeof localStorage !== 'undefined') {
      const stored = localStorage.getItem('theme');
      if (stored === 'light' || stored === 'dark') return stored;
    }
    return 'light';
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

  const setThemeExplicit = (next: Theme) => {
    setTheme(next);
  };

  return (
    <ThemeContext.Provider value={{ theme, toggleTheme, setTheme: setThemeExplicit }}>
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
