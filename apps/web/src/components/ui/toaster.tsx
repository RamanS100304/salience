'use client';

import { useTheme } from 'next-themes';
import { Toaster as SonnerToaster } from 'sonner';

/**
 * The toast surface, mounted once in the root layout.
 *
 * Styled through the product's CSS variables rather than sonner's own theme, so
 * a toast is visibly the same material as a card or a popover. It follows the
 * resolved theme, which matters because sonner otherwise renders a light toast
 * over a dark application.
 */
export function Toaster() {
  const { resolvedTheme } = useTheme();

  return (
    <SonnerToaster
      theme={resolvedTheme === 'light' ? 'light' : 'dark'}
      position="bottom-right"
      // Long enough to read a sentence, short enough not to sit over the UI.
      duration={4000}
      closeButton
      toastOptions={{
        classNames: {
          toast:
            'group rounded-xl border border-border bg-popover text-popover-foreground shadow-xl',
          description: 'text-muted-foreground',
          actionButton: 'bg-primary text-primary-foreground',
          cancelButton: 'bg-muted text-muted-foreground',
          success: '[&_[data-icon]]:text-risk-low',
          error: '[&_[data-icon]]:text-destructive',
        },
      }}
    />
  );
}
