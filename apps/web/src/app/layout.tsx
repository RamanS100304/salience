import { GeistMono } from 'geist/font/mono';
import { GeistSans } from 'geist/font/sans';
import type { Metadata, Viewport } from 'next';

import { Providers } from '@/app/providers';
import { APP_DESCRIPTION, APP_NAME, APP_TAGLINE } from '@/lib/constants';
import { cn } from '@/lib/utils';

import './globals.css';

/**
 * Geist ships its font files inside the npm package, so the typeface is
 * self-hosted and the build never reaches out to Google Fonts. That matters
 * more than it sounds: `next/font/google` fetches at build time, which turns
 * every offline machine, restricted network, and locked-down CI runner into a
 * hard build failure for a purely cosmetic dependency.
 */

export const metadata: Metadata = {
  title: {
    default: `${APP_NAME} — ${APP_TAGLINE}`,
    template: `%s · ${APP_NAME}`,
  },
  description: APP_DESCRIPTION,
  applicationName: APP_NAME,
  robots: { index: false, follow: false },
};

export const viewport: Viewport = {
  themeColor: [
    { media: '(prefers-color-scheme: dark)', color: '#09090B' },
    { media: '(prefers-color-scheme: light)', color: '#FFFFFF' },
  ],
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    // suppressHydrationWarning is required by next-themes: it writes the theme
    // class onto <html> before React hydrates, which is a deliberate mismatch.
    //
    // data-scroll-behavior (M6): globals.css scrolls smoothly, and Next 15.5
    // warns that a later version will stop switching that off during route
    // changes unless told to. This keeps today's behaviour — an instant jump on
    // navigation, smooth scrolling within a page — and silences the warning the
    // first client-side navigation printed (M6's range controls were the first).
    <html lang="en" className="dark" data-scroll-behavior="smooth" suppressHydrationWarning>
      <body className={cn(GeistSans.variable, GeistMono.variable, 'min-h-dvh font-sans')}>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
