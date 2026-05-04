import React, { createContext, useContext, useEffect, useRef, useState } from 'react';
import { authApi } from '../services/authApi';
import { saasApi } from '../services/saasApi';

type Theme = 'light' | 'dark';

interface ThemeContextType {
  theme: Theme;
  toggleTheme: () => void;
  /** Explicit setter — used by segmented Light/Dark controls where
   *  clicking the already-active option should be a no-op. */
  setTheme: (next: Theme) => void;
}

const ThemeContext = createContext<ThemeContextType | undefined>(undefined);

/** Identify the active auth mode by looking at localStorage tokens. The
 *  staff/internal tokens live under ``auth_token`` and SaaS tokens under
 *  ``saas_token`` — when both exist (rare), the ``is_saas_user`` marker set
 *  by login flows wins so the right service is used. Read directly from
 *  storage instead of importing helpers so this works during the very first
 *  render before any of those modules mount. */
type AuthMode = 'saas' | 'internal' | null;
const detectAuthMode = (): AuthMode => {
  if (typeof localStorage === 'undefined') return null;
  const isSaas = localStorage.getItem('is_saas_user') === 'true';
  const saasToken = localStorage.getItem('saas_token');
  const authToken = localStorage.getItem('auth_token');
  if (isSaas && saasToken) return 'saas';
  if (authToken) return 'internal';
  // Fallback: a SaaS token alone (without the marker) still means SaaS.
  if (saasToken) return 'saas';
  return null;
};

export const ThemeProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [theme, setTheme] = useState<Theme>(() => {
    // Theme is global across the entire app — dashboard, auth pages, and
    // every inner surface — and persists per-device in localStorage. Once
    // the user is authenticated, ThemeContext also syncs the choice to
    // their server profile so it follows them across devices (see the
    // useEffects below that fetch on mount and PATCH on change).
    //
    // First-time visitors land on light mode; the moon/sun toggle in the
    // McHeader and the profile dropdown lets them flip whenever they want.
    if (typeof localStorage !== 'undefined') {
      const stored = localStorage.getItem('theme');
      if (stored === 'light' || stored === 'dark') return stored;
    }
    return 'light';
  });

  // Track whether the *current* theme value originated from the user (or
  // first-load localStorage) vs. a server-side hydration. We only PATCH the
  // server when the user actually changed it — applying a server-fetched
  // value back to the server would be a silly round-trip on every mount.
  const isUserChange = useRef(true);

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

    // Cross-device sync: fire-and-forget PATCH the server with the new value
    // when the change came from the user. We deliberately do not ``await``
    // — the UI must stay instant, and a network failure should not block
    // the local theme switch (Tier 2 already persisted it to localStorage).
    if (!isUserChange.current) {
      // Reset for the next change; do not push back to server.
      isUserChange.current = true;
      return;
    }
    const mode = detectAuthMode();
    if (mode === 'saas') {
      saasApi.updateProfile({ theme }).catch(() => {
        // Swallow — theme already persisted client-side; next mount will
        // try again to pull the server value.
      });
    } else if (mode === 'internal') {
      authApi.updateProfile({ theme }).catch(() => {
        // Swallow — same rationale.
      });
    }
  }, [theme]);

  // Mount-time hydration: if the user is authenticated and their profile
  // carries a server-side ``theme``, adopt it. This is what makes the
  // preference follow the user across devices. Unauthenticated visitors
  // (the auth pages mount this provider too) keep whatever localStorage had.
  useEffect(() => {
    let cancelled = false;
    const mode = detectAuthMode();
    if (mode === null) return;

    const apply = (serverTheme: unknown) => {
      if (cancelled) return;
      if (serverTheme !== 'light' && serverTheme !== 'dark') return;
      // Mark this update as server-originated so the [theme] effect above
      // does not bounce it back to the server.
      isUserChange.current = false;
      setTheme(serverTheme);
    };

    if (mode === 'saas') {
      saasApi
        .getProfile()
        .then((p) => apply(p?.theme))
        .catch(() => {
          /* unauthenticated/expired — fall back to localStorage value */
        });
    } else {
      authApi
        .getCurrentUser()
        .then((u) => apply((u as { theme?: 'light' | 'dark' | null }).theme))
        .catch(() => {
          /* unauthenticated/expired — fall back to localStorage value */
        });
    }

    return () => {
      cancelled = true;
    };
    // Run once per mount. Auth state changes (login/logout) remount the
    // provider tree in this app, so we don't need to rebind on token churn.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const toggleTheme = () => {
    isUserChange.current = true;
    setTheme(prevTheme => prevTheme === 'light' ? 'dark' : 'light');
  };

  const setThemeExplicit = (next: Theme) => {
    isUserChange.current = true;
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
