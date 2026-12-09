/**
 * TripPilot design tokens, as Tailwind utilities.
 *
 * Every colour is a CSS variable holding an `R G B` triplet (defined in
 * src/index.css, one set per theme), so `bg-brand/20` and `text-fg-2` both work
 * and a theme switch is a single attribute change with no `dark:` variants needed.
 * The concept and rules are in docs/FRONTEND_DESIGN.md.
 */
const rgb = (name) => `rgb(var(${name}) / <alpha-value>)`;

/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  darkMode: ['selector', '[data-theme="dark"]'],
  theme: {
    extend: {
      colors: {
        bg: rgb('--bg'),
        surface: { DEFAULT: rgb('--surface'), 2: rgb('--surface-2'), 3: rgb('--surface-3') },
        line: rgb('--line'),
        fg: { DEFAULT: rgb('--fg'), 2: rgb('--fg-2'), 3: rgb('--fg-3') },
        brand: { DEFAULT: rgb('--brand'), 2: rgb('--brand-2'), ink: rgb('--brand-ink') },
        teal: rgb('--teal'),
        sky: rgb('--sky'),
        violet: rgb('--violet'),
        success: rgb('--success'),
        warning: rgb('--warning'),
        danger: rgb('--danger'),
      },
      fontFamily: {
        display: ['"Fraunces Variable"', 'ui-serif', 'Georgia', 'serif'],
        sans: ['"Inter Variable"', 'ui-sans-serif', 'system-ui', 'sans-serif'],
        mono: ['"JetBrains Mono Variable"', 'ui-monospace', 'SFMono-Regular', 'monospace'],
      },
      fontSize: {
        '2xs': ['0.6875rem', { lineHeight: '1rem', letterSpacing: '0.04em' }],
      },
      borderRadius: {
        sm: '8px',
        md: '12px',
        lg: '16px',
        xl: '24px',
        '2xl': '32px',
      },
      boxShadow: {
        card: 'var(--shadow-card)',
        pop: 'var(--shadow-pop)',
        glow: 'var(--shadow-glow)',
        inset: 'var(--shadow-inset)',
      },
      backgroundImage: {
        'brand-gradient': 'var(--brand-gradient)',
        horizon: 'var(--horizon)',
      },
      transitionTimingFunction: {
        soft: 'cubic-bezier(0.22, 1, 0.36, 1)',
      },
      keyframes: {
        shimmer: { '100%': { transform: 'translateX(100%)' } },
        'pulse-soft': { '0%,100%': { opacity: '1' }, '50%': { opacity: '0.45' } },
        'route-dash': { to: { strokeDashoffset: '-24' } },
        'fade-up': {
          from: { opacity: '0', transform: 'translateY(8px)' },
          to: { opacity: '1', transform: 'translateY(0)' },
        },
        float: { '0%,100%': { transform: 'translateY(0)' }, '50%': { transform: 'translateY(-6px)' } },
      },
      animation: {
        shimmer: 'shimmer 1.6s infinite',
        'pulse-soft': 'pulse-soft 1.6s ease-in-out infinite',
        'route-dash': 'route-dash 1.2s linear infinite',
        'fade-up': 'fade-up 0.4s cubic-bezier(0.22, 1, 0.36, 1) both',
        float: 'float 6s ease-in-out infinite',
      },
    },
  },
  plugins: [],
};
