'use client';

import { AlertTriangle, RotateCcw } from 'lucide-react';
import { useEffect } from 'react';

import { Button } from '@/components/ui/button';

/**
 * Root error boundary.
 *
 * Shows what failed and offers the one action that can help, rather than a
 * blank screen. The digest is the only handle a user has on a server-side
 * failure, so it is displayed rather than hidden.
 */
export default function GlobalError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    console.error('[Salience] unhandled error', error);
  }, [error]);

  return (
    <main className="flex min-h-dvh items-center justify-center px-6">
      <div className="w-full max-w-md space-y-6 text-center">
        <div className="border-border bg-surface mx-auto flex size-12 items-center justify-center rounded-xl border">
          <AlertTriangle className="text-risk-high size-5" aria-hidden />
        </div>
        <div className="space-y-2">
          <h1 className="text-xl font-semibold tracking-tight">Something went wrong</h1>
          <p className="text-muted-foreground text-sm leading-relaxed">
            The page could not be rendered. If this keeps happening, quote the reference below.
          </p>
        </div>
        {error.digest ? (
          <p className="text-muted-foreground font-mono text-xs">ref: {error.digest}</p>
        ) : null}
        <Button onClick={reset} variant="outline">
          <RotateCcw aria-hidden />
          Try again
        </Button>
      </div>
    </main>
  );
}
