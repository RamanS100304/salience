'use client';

import { ThemeProvider } from 'next-themes';

import { QueryProvider } from '@/lib/query/provider';

/**
 * Client-side providers, mounted once in the root layout.
 *
 * `defaultTheme="dark"` is the product decision from ADR-011, and
 * `disableTransitionOnChange` stops every colour on the page from animating
 * during a theme switch, which reads as a flash rather than a transition.
 */
export function Providers({ children }: { children: React.ReactNode }) {
  return (
    <ThemeProvider
      attribute="class"
      defaultTheme="dark"
      enableSystem={false}
      disableTransitionOnChange
    >
      <QueryProvider>{children}</QueryProvider>
    </ThemeProvider>
  );
}
