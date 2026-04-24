import js from '@eslint/js'
import globals from 'globals'
import reactHooks from 'eslint-plugin-react-hooks'
import reactRefresh from 'eslint-plugin-react-refresh'
import tseslint from 'typescript-eslint'
import { defineConfig, globalIgnores } from 'eslint/config'

export default defineConfig([
  globalIgnores(['dist']),
  {
    files: ['**/*.{ts,tsx}'],
    extends: [
      js.configs.recommended,
      tseslint.configs.recommended,
      reactHooks.configs['recommended-latest'],
      reactRefresh.configs.vite,
    ],
    languageOptions: {
      ecmaVersion: 2020,
      globals: globals.browser,
    },
    rules: {
      // Upgrade to error after the 2026-04-15 outage: an unmemoized
      // getAuthHeaders was in a useCallback dep array, breaking identity
      // stability and causing an infinite-fetch loop that saturated the
      // DB pool. This rule would have caught it at PR time.
      'react-hooks/exhaustive-deps': 'error',
    },
  },
])
