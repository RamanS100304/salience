import type { Config } from 'tailwindcss';
import animate from 'tailwindcss-animate';

/**
 * Tailwind is configured entirely against CSS variables (ADR-011).
 *
 * No component may write a hex value. Themes therefore change in exactly one
 * place — `globals.css` — and the same class names render correctly in dark and
 * light without a single conditional in a component.
 */
const config: Config = {
  darkMode: ['class'],
  content: ['./src/**/*.{ts,tsx}'],
  theme: {
    container: {
      center: true,
      padding: '2rem',
      screens: { '2xl': '1400px' },
    },
    extend: {
      colors: {
        border: 'hsl(var(--border))',
        input: 'hsl(var(--input))',
        ring: 'hsl(var(--ring))',
        background: 'hsl(var(--background))',
        foreground: 'hsl(var(--foreground))',
        primary: {
          DEFAULT: 'hsl(var(--primary))',
          foreground: 'hsl(var(--primary-foreground))',
        },
        secondary: {
          DEFAULT: 'hsl(var(--secondary))',
          foreground: 'hsl(var(--secondary-foreground))',
        },
        destructive: {
          DEFAULT: 'hsl(var(--destructive))',
          foreground: 'hsl(var(--destructive-foreground))',
        },
        muted: {
          DEFAULT: 'hsl(var(--muted))',
          foreground: 'hsl(var(--muted-foreground))',
        },
        accent: {
          DEFAULT: 'hsl(var(--accent))',
          foreground: 'hsl(var(--accent-foreground))',
        },
        popover: {
          DEFAULT: 'hsl(var(--popover))',
          foreground: 'hsl(var(--popover-foreground))',
        },
        card: {
          DEFAULT: 'hsl(var(--card))',
          foreground: 'hsl(var(--card-foreground))',
        },
        surface: {
          DEFAULT: 'hsl(var(--surface))',
          elevated: 'hsl(var(--surface-elevated))',
        },
        risk: {
          high: 'hsl(var(--risk-high))',
          medium: 'hsl(var(--risk-medium))',
          low: 'hsl(var(--risk-low))',
        },
        emotion: {
          despair: 'hsl(var(--emotion-despair))',
          anxiety: 'hsl(var(--emotion-anxiety))',
          anger: 'hsl(var(--emotion-anger))',
          sadness: 'hsl(var(--emotion-sadness))',
          fear: 'hsl(var(--emotion-fear))',
          hope: 'hsl(var(--emotion-hope))',
          neutral: 'hsl(var(--emotion-neutral))',
          joy: 'hsl(var(--emotion-joy))',
        },
        tag: {
          slate: 'hsl(var(--tag-slate))',
          blue: 'hsl(var(--tag-blue))',
          teal: 'hsl(var(--tag-teal))',
          green: 'hsl(var(--tag-green))',
          amber: 'hsl(var(--tag-amber))',
          orange: 'hsl(var(--tag-orange))',
          pink: 'hsl(var(--tag-pink))',
          purple: 'hsl(var(--tag-purple))',
        },
      },
      borderRadius: {
        xl: 'calc(var(--radius) + 4px)',
        lg: 'var(--radius)',
        md: 'calc(var(--radius) - 2px)',
        sm: 'calc(var(--radius) - 4px)',
      },
      fontFamily: {
        // Set on <body> by the Geist next/font loaders in the root layout.
        sans: ['var(--font-geist-sans)', 'ui-sans-serif', 'system-ui', 'sans-serif'],
        mono: ['var(--font-geist-mono)', 'ui-monospace', 'SFMono-Regular', 'monospace'],
      },
      transitionTimingFunction: {
        // The design system's single easing curve (§8.2).
        pulse: 'cubic-bezier(0.16, 1, 0.3, 1)',
      },
      keyframes: {
        'fade-up': {
          from: { opacity: '0', transform: 'translateY(8px)' },
          to: { opacity: '1', transform: 'translateY(0)' },
        },
        shimmer: {
          '100%': { transform: 'translateX(100%)' },
        },
      },
      animation: {
        'fade-up': 'fade-up 0.3s cubic-bezier(0.16, 1, 0.3, 1) both',
        shimmer: 'shimmer 1.6s infinite',
      },
    },
  },
  plugins: [animate],
};

export default config;
