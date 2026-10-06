import { cn } from '@/lib/utils';

/**
 * Progress towards a known end.
 *
 * Distinct from `ConfidenceMeter`, which is a reading on a scale. `value` and
 * `max` are counts; omit `value` for the indeterminate case, where the bar
 * pulses instead of filling — and respects reduced motion through the global
 * rule in `globals.css`.
 */
interface ProgressBarProps {
  value?: number;
  max: number;
  label: string;
  className?: string;
}

export function ProgressBar({ value, max, label, className }: ProgressBarProps) {
  const determinate = value !== undefined && max > 0;
  const percent = determinate ? Math.min(100, Math.max(0, (value / max) * 100)) : 0;

  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={determinate ? max : undefined}
      aria-valuenow={determinate ? value : undefined}
      className={cn('bg-secondary h-2 overflow-hidden rounded-full', className)}
    >
      <div
        className={cn(
          'bg-primary ease-pulse h-full rounded-full transition-[width] duration-500',
          !determinate && 'w-1/3 animate-pulse',
        )}
        style={determinate ? { width: `${percent}%` } : undefined}
      />
    </div>
  );
}
