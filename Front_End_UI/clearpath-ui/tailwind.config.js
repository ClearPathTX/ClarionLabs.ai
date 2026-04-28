/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        // ClarionAI Futuristic Theme - Navy & Cyan
        primary: {
          50: '#e6f0ff',
          100: '#b3d9ff',
          200: '#80c2ff',
          300: '#4dabff',
          400: '#1a94ff',
          500: '#0080ff', // Main primary
          600: '#0066cc',
          700: '#004d99',
          800: '#003366',
          900: '#001a33',
        },
        navy: {
          50: '#e8edf3',
          100: '#d1dbe7',
          200: '#a3b7cf',
          300: '#7593b7',
          400: '#476f9f',
          500: '#1e3a5f', // Main navy (from logo)
          600: '#182e4c',
          700: '#122339',
          800: '#0c1726',
          900: '#060c13',
        },
        cyan: {
          50: '#e6ffff',
          100: '#b3ffff',
          200: '#80ffff',
          300: '#4dffff',
          400: '#1affff',
          500: '#00e6e6', // Futuristic cyan accent
          600: '#00b8b8',
          700: '#008a8a',
          800: '#005c5c',
          900: '#002e2e',
        },
        green: {
          50: '#f0f7ed',
          100: '#d9ead0',
          200: '#b3d5a1',
          300: '#8dc072',
          400: '#79b356',
          500: '#6B9D3E', // ClearPath green
          600: '#567e32',
          700: '#415e26',
          800: '#2c3f19',
          900: '#161f0d',
        },
        'gray-ink': '#0f1419',
        background: '#0a0e14',
        'surface': '#151b23',
        'surface-light': '#1e2631',

        /* Clarion design-system palette — additive, dark-first.
         * Use bg-clarion-canvas, text-clarion-ink, etc. */
        clarion: {
          canvas:    '#0a1628',
          surface:   '#111f33',
          surface2:  '#18293f',
          surface3:  '#1f3250',
          ink:       '#ffffff',
          'ink-soft': 'rgba(240, 246, 255, 0.68)',
          'ink-mute': 'rgba(240, 246, 255, 0.38)',
          teal:      '#00c3b4',
          'teal-ink':  '#00302c',
          'teal-soft': 'rgba(0, 195, 180, 0.14)',
          'teal-line': 'rgba(0, 195, 180, 0.30)',
          rose:      '#ff4789',
          'rose-ink':  '#4a0f26',
          'rose-soft': 'rgba(255, 71, 137, 0.14)',
          'rose-line': 'rgba(255, 71, 137, 0.34)',
          hairline:  'rgba(255, 255, 255, 0.08)',
          divider:   'rgba(255, 255, 255, 0.14)',
        },
      },
      borderRadius: {
        'brand': '10px',
        'brand-lg': '16px',
        'bento': '20px',
        /* Clarion radii — also exposed as --radius-r-* CSS vars in index.css. */
        'r-sm':   '6px',
        'r-md':   '10px',
        'r-lg':   '12px',
        'r-card': '20px',
        'r-pill': '999px',
      },
      fontFamily: {
        sans: ['Inter', 'system-ui', 'sans-serif'],
        mono: ['JetBrains Mono', 'Fira Code', 'monospace'],
      },
      maxWidth: {
        'app': '1440px',
      },
      boxShadow: {
        'glow-sm': '0 0 10px rgba(0, 128, 255, 0.3)',
        'glow': '0 0 20px rgba(0, 128, 255, 0.4)',
        'glow-lg': '0 0 30px rgba(0, 128, 255, 0.5)',
        'glow-cyan': '0 0 20px rgba(0, 230, 230, 0.4)',
        'inner-glow': 'inset 0 0 20px rgba(0, 128, 255, 0.2)',
      },
      animation: {
        'pulse-glow': 'pulse-glow 2s ease-in-out infinite',
        'float': 'float 3s ease-in-out infinite',
      },
      keyframes: {
        'pulse-glow': {
          '0%, 100%': { boxShadow: '0 0 20px rgba(0, 128, 255, 0.4)' },
          '50%': { boxShadow: '0 0 30px rgba(0, 128, 255, 0.6)' },
        },
        'float': {
          '0%, 100%': { transform: 'translateY(0px)' },
          '50%': { transform: 'translateY(-10px)' },
        },
      },
      backgroundImage: {
        'grid-pattern': 'linear-gradient(rgba(0, 128, 255, 0.05) 1px, transparent 1px), linear-gradient(90deg, rgba(0, 128, 255, 0.05) 1px, transparent 1px)',
        'hexagon-pattern': `url("data:image/svg+xml,%3Csvg width='50' height='50' viewBox='0 0 50 50' xmlns='http://www.w3.org/2000/svg'%3E%3Cpath d='M25 0 L45 12.5 L45 37.5 L25 50 L5 37.5 L5 12.5 Z' fill='none' stroke='rgba(0,128,255,0.05)' stroke-width='1'/%3E%3C/svg%3E")`,
      },
      backgroundSize: {
        'grid': '30px 30px',
      },
    },
  },
  plugins: [
    require('@tailwindcss/typography'),
    require('daisyui'),
  ],
  daisyui: {
    themes: [
      "light", "dark", "cupcake", "corporate", "retro", "cyberpunk",
      "valentine", "aqua", "lofi", "fantasy", "luxury", "dracula",
      "business", "night", "coffee", "winter", "nord", "sunset"
    ],
    darkTheme: "dark",
    base: true,
    styled: true,
    utils: true,
  },
}
