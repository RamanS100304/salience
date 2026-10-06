'use client';

import { MotionConfig } from 'framer-motion';
import { ThemeProvider } from 'next-themes';

import { Toaster } from '@/components/ui/toaster';
import { QueryProvider } from '@/lib/query/provider';

/**
 * Client-side providers, mounted once in the root layout.
 *
 * `defaultTheme="dark"` is the product decision from ADR-011, and
 * `disableTransitionOnChange` stops every colour on the page from animating
 * during a theme switch, which reads as a flash rather than a transition.
 *
 * `MotionConfig reducedMotion="user"` is what makes Framer Motion honour
 * `prefers-reduced-motion`. Its default is `"never"`, and the CSS rule in
 * `globals.css` cannot reach it: Framer animates through the Web Animations
 * API and inline styles, not CSS transitions. Until M5b nothing set it, so
 * `FadeIn` and `PageTransition` moved for people who had asked them not to.
 *
 * The toaster lives inside `ThemeProvider` because it reads the resolved theme,
 * and at the root rather than inside the application shell so that the
 * authentication screens — which have no shell — can raise a toast too.
 */
export function Providers({ children }: { children: React.ReactNode }) {
  return (
    <ThemeProvider
      attribute="class"
      defaultTheme="dark"
      enableSystem={false}
      disableTransitionOnChange
    >
      <MotionConfig reducedMotion="user">
        <QueryProvider>
          {children}
          <Toaster />
        </QueryProvider>
      </MotionConfig>
    </ThemeProvider>
  );
}
