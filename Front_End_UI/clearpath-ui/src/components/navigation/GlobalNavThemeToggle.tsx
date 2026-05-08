import { Moon, Sun } from 'lucide-react'
import { useTheme } from '../../context/ThemeContext'

/* Sun/moon segmented toggle for the GlobalNav. Mirrors the McHeader
 * `.mc-theme` pattern visually but with `.global-nav-theme` so the
 * styling can evolve independently. Both share `useTheme()` so all
 * surfaces stay in sync. */

export function GlobalNavThemeToggle() {
  const { theme, toggleTheme } = useTheme()

  return (
    <div className="global-nav-theme" role="group" aria-label="Theme">
      <button
        type="button"
        className={`global-nav-theme-btn${theme === 'dark' ? ' on' : ''}`}
        aria-label="Dark mode"
        aria-pressed={theme === 'dark'}
        onClick={() => { if (theme !== 'dark') toggleTheme() }}
      >
        <Moon size={13} />
      </button>
      <button
        type="button"
        className={`global-nav-theme-btn${theme === 'light' ? ' on' : ''}`}
        aria-label="Light mode"
        aria-pressed={theme === 'light'}
        onClick={() => { if (theme !== 'light') toggleTheme() }}
      >
        <Sun size={13} />
      </button>
    </div>
  )
}

export default GlobalNavThemeToggle
