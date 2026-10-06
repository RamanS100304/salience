import { formatConfidence } from '@/lib/format';
import { cn } from '@/lib/utils';

/**
 * How sure a model was, as a bar and a number.
 *
 * Confidence is not risk, so the fill is the brand colour and never a risk hue:
 * a long red bar beside a "Low" badge would say the opposite of what the
 * number means. The percentage is always printed; the bar is the glance, not
 * the information.
 *
 * `role="meter"` rather than `progressbar`: this is a value on a known scale,
 * not progress towards completion.
 */
interface ConfidenceMeterProps {
  /** 0–1, as the API returns it. */
  value: number;
  /** What this is the confidence *of*, e.g. "Risk confidence". Read aloud. */
  label: string;
  /** Show the label above the bar. Off in a dense row where context is obvious. */
  showLabel?: boolean;
  className?: string;
}

export function ConfidenceMeter({
  value,
  label,
  showLabel = true,
  className,
}: ConfidenceMeterProps) {
  const clamped = Math.min(1, Math.max(0, value));
  const percent = Math.round(clamped * 100);

  return (
    <div className={cn('space-y-1.5', className)}>
      <div className="flex items-baseline justify-between gap-3 text-xs">
        {showLabel ? <span className="text-muted-foreground">{label}</span> : null}
        <span className="text-foreground ml-auto font-medium tabular-nums">
          {formatConfidence(clamped)}
        </span>
      </div>
      <div
        role="meter"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
        aria-valuetext={`${percent} percent`}
        className="bg-secondary h-1.5 overflow-hidden rounded-full"
      >
        <div
          className="bg-primary ease-pulse h-full rounded-full transition-[width] duration-500"
          style={{ width: `${percent}%` }}
        />
      </div>
    </div>
  );
}
