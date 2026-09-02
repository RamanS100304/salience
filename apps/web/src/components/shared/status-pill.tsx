import { cn } from '@/lib/utils';

export type SystemStatus = 'ok' | 'degraded' | 'failed';

const STATUS_STYLES: Record<SystemStatus, { dot: string; text: string; label: string }> = {
  ok: { dot: 'bg-risk-low', text: 'text-risk-low', label: 'Operational' },
  degraded: { dot: 'bg-risk-medium', text: 'text-risk-medium', label: 'Degraded' },
  failed: { dot: 'bg-risk-high', text: 'text-risk-high', label: 'Unavailable' },
};

/**
 * A status indicator that pairs the colour with a word.
 *
 * Never colour alone (§8.2): the label is not decoration, it is the accessible
 * half of the signal.
 */
export function StatusPill({ status, label }: { status: SystemStatus; label?: string }) {
  const style = STATUS_STYLES[status];
  return (
    <span
      className={cn(
        'border-border bg-surface/60 inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs font-medium',
        style.text,
      )}
    >
      <span className={cn('size-1.5 rounded-full', style.dot)} aria-hidden />
      {label ?? style.label}
    </span>
  );
}
