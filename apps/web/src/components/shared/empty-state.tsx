import type { LucideIcon } from 'lucide-react';
import { Inbox } from 'lucide-react';

import { cn } from '@/lib/utils';

/**
 * The state a list is in before it has anything in it.
 *
 * An empty list is not an error and must not look like one. Every empty state
 * in the product answers three questions in the same order: what would be here,
 * why it is not, and what to do about it — the action is the part that is
 * usually forgotten, and the only part that helps.
 *
 * Rendered as a server component: it holds no state, so making it a client
 * component would ship JavaScript to display a paragraph.
 */
interface EmptyStateProps {
  title: string;
  description?: React.ReactNode;
  icon?: LucideIcon;
  /** The way out — usually a button that creates the missing thing. */
  action?: React.ReactNode;
  /** Extra guidance under the action, e.g. an import hint. */
  footer?: React.ReactNode;
  /** `card` draws a dashed container; `bare` sits inside one already. */
  variant?: 'card' | 'bare';
  className?: string;
}

export function EmptyState({
  title,
  description,
  icon: Icon = Inbox,
  action,
  footer,
  variant = 'card',
  className,
}: EmptyStateProps) {
  return (
    <div
      className={cn(
        'flex flex-col items-center justify-center px-6 py-14 text-center',
        variant === 'card' && 'border-border rounded-xl border border-dashed',
        className,
      )}
    >
      <span className="border-border bg-surface mb-5 flex size-11 items-center justify-center rounded-xl border">
        <Icon className="text-muted-foreground size-5" aria-hidden />
      </span>

      <p className="text-base font-medium">{title}</p>

      {description ? (
        <p className="text-muted-foreground mt-2 max-w-md text-sm leading-relaxed">{description}</p>
      ) : null}

      {action ? <div className="mt-6 flex flex-wrap justify-center gap-2">{action}</div> : null}

      {footer ? <div className="text-muted-foreground mt-5 text-xs">{footer}</div> : null}
    </div>
  );
}
