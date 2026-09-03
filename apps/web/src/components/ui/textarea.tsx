import * as React from 'react';

import { cn } from '@/lib/utils';

/**
 * Multi-line text input.
 *
 * Deliberately not auto-growing. The composer wraps this in its own sizing
 * logic because it is the only place where the height should follow the
 * content; a textarea that resizes everywhere makes a form's layout shift while
 * someone types in it.
 */
const Textarea = React.forwardRef<HTMLTextAreaElement, React.ComponentProps<'textarea'>>(
  ({ className, ...props }, ref) => (
    <textarea
      ref={ref}
      className={cn(
        'border-input bg-surface/60 flex min-h-20 w-full rounded-lg border px-3 py-2 text-sm',
        'ease-pulse transition-colors duration-150',
        'placeholder:text-muted-foreground',
        'focus-visible:border-ring focus-visible:ring-ring/40 focus-visible:outline-none focus-visible:ring-2',
        'disabled:cursor-not-allowed disabled:opacity-50',
        'aria-[invalid=true]:border-destructive aria-[invalid=true]:ring-destructive/30',
        className,
      )}
      {...props}
    />
  ),
);
Textarea.displayName = 'Textarea';

export { Textarea };
