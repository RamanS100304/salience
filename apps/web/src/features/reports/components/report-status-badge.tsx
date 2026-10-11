import { Ban, CheckCircle2, Clock, Loader2, XCircle, type LucideIcon } from 'lucide-react';

import { cn } from '@/lib/utils';
import type { ReportStatus } from '@/types/api';

import { STATUS_LABEL } from '../describe';

const STYLE: Record<ReportStatus, { icon: LucideIcon; className: string }> = {
  PENDING: { icon: Clock, className: 'text-muted-foreground' },
  GENERATING: { icon: Loader2, className: 'text-foreground' },
  READY: { icon: CheckCircle2, className: 'text-risk-low' },
  FAILED: { icon: XCircle, className: 'text-destructive' },
  WITHDRAWN: { icon: Ban, className: 'text-muted-foreground' },
};

/**
 * A report's status: an icon and a word, never a colour alone (invariant 6).
 *
 * The spinner turns only for a reader who allows motion (`motion-safe`); for
 * everyone else "Being made" says the same thing standing still.
 */
export function ReportStatusBadge({
  status,
  className,
}: {
  status: ReportStatus;
  className?: string;
}) {
  const { icon: Icon, className: tone } = STYLE[status];
  return (
    <span
      className={cn(
        'border-border bg-surface/60 inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-xs font-medium',
        tone,
        className,
      )}
    >
      <Icon
        className={cn('size-3.5', status === 'GENERATING' && 'motion-safe:animate-spin')}
        aria-hidden
      />
      {STATUS_LABEL[status]}
    </span>
  );
}
