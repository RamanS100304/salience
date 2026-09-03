'use client';

import { RotateCcw } from 'lucide-react';
import { useEffect } from 'react';

import { ErrorState } from '@/components/shared/error-state';
import { Button } from '@/components/ui/button';

/**
 * The error boundary for everything inside the shell.
 *
 * Distinct from the root boundary in `app/error.tsx`: this one renders *inside*
 * the navigation, so a failed page leaves the sidebar, the breadcrumbs and the
 * user menu intact and the user can move somewhere else. Replacing the whole
 * application with a full-screen apology because one page failed is a worse
 * experience and, on a dashboard, an alarming one.
 */
export default function AppError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    console.error('[Salience] page error', error);
  }, [error]);

  return (
    <ErrorState
      title="This page could not be loaded"
      description={
        error.digest
          ? `Something failed while rendering. Quote reference ${error.digest} if it keeps happening.`
          : 'Something failed while rendering this page.'
      }
      action={
        <Button variant="outline" onClick={reset}>
          <RotateCcw aria-hidden />
          Try again
        </Button>
      }
    />
  );
}
