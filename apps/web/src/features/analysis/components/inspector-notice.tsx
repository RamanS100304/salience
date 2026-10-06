import type { LucideIcon } from 'lucide-react';

import { cn } from '@/lib/utils';

/**
 * A short statement inside the inspector: an icon, what is true, what to do.
 *
 * Smaller than `EmptyState`, which is shaped for a whole page region. The
 * inspector is a narrow column that stacks several sections, and a 56-pixel icon
 * with 56 pixels of padding for "not analysed yet" would push everything useful
 * off the screen.
 */
export function InspectorNotice({
  icon: Icon,
  title,
  children,
  action,
  tone = 'neutral',
  className,
}: {
  icon: LucideIcon;
  title: string;
  children?: React.ReactNode;
  action?: React.ReactNode;
  tone?: 'neutral' | 'warning';
  className?: string;
}) {
  return (
    <div
      className={cn(
        'flex gap-3 rounded-lg border px-4 py-3',
        tone === 'warning'
          ? 'border-risk-medium/30 bg-risk-medium/5'
          : 'border-border bg-surface/40',
        className,
      )}
    >
      <Icon
        className={cn(
          'mt-0.5 size-4 shrink-0',
          tone === 'warning' ? 'text-risk-medium' : 'text-muted-foreground',
        )}
        aria-hidden
      />
      <div className="min-w-0 flex-1 space-y-1.5">
        <p className="text-sm font-medium">{title}</p>
        {children ? (
          <div className="text-muted-foreground space-y-1.5 text-sm leading-relaxed">
            {children}
          </div>
        ) : null}
        {action ? <div className="flex flex-wrap gap-2 pt-1">{action}</div> : null}
      </div>
    </div>
  );
}
