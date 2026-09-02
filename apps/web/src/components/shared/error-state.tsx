import { AlertTriangle } from 'lucide-react';

import { ApiError } from '@/lib/api/problem';
import { cn } from '@/lib/utils';

/**
 * The state a view is in when it could not load.
 *
 * Distinct from `EmptyState` on purpose: "there is nothing here" and "we could
 * not find out whether there is anything here" are different facts, and showing
 * the first when the second is true quietly tells the user their data is gone.
 *
 * When the failure is an `ApiError` the component surfaces the machine-readable
 * code and the request id. Those two strings are what turn "it didn't work"
 * into a log line someone can actually find, and they cost one line of UI.
 */
interface ErrorStateProps {
  title?: string;
  description?: React.ReactNode;
  /** The caught value. Anything non-`ApiError` is reported without detail. */
  error?: unknown;
  /** A retry control, or a link somewhere useful. */
  action?: React.ReactNode;
  variant?: 'card' | 'bare';
  className?: string;
}

export function ErrorState({
  title = 'Something went wrong',
  description,
  error,
  action,
  variant = 'card',
  className,
}: ErrorStateProps) {
  const apiError = error instanceof ApiError ? error : null;
  const detail = description ?? apiError?.detailOrMessage ?? 'The data could not be loaded.';

  return (
    <div
      className={cn(
        'flex flex-col items-center justify-center px-6 py-14 text-center',
        variant === 'card' && 'border-destructive/25 bg-destructive/5 rounded-xl border',
        className,
      )}
    >
      <span className="border-destructive/30 bg-destructive/10 mb-5 flex size-11 items-center justify-center rounded-xl border">
        <AlertTriangle className="text-destructive size-5" aria-hidden />
      </span>

      <p className="text-base font-medium">{title}</p>
      <p className="text-muted-foreground mt-2 max-w-md text-sm leading-relaxed">{detail}</p>

      {action ? <div className="mt-6 flex flex-wrap justify-center gap-2">{action}</div> : null}

      {apiError ? (
        <p className="text-muted-foreground mt-5 font-mono text-[11px]">
          {apiError.code}
          {apiError.requestId ? ` · ${apiError.requestId}` : ''}
        </p>
      ) : null}
    </div>
  );
}
