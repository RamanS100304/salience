import { RISK_TOKENS } from '@/lib/design/tokens';
import { cn } from '@/lib/utils';
import type { RiskLevel } from '@/types/api';

/**
 * A risk level, as a word, an icon and a hue.
 *
 * Colour never carries meaning alone (§8.2, frontend invariant 6): the label is
 * the finding, the signal-strength icon repeats it as a shape, and the hue only
 * helps a reader scan. The icon is deliberately ordinal bars rather than a
 * warning triangle and a tick: a tick on "Low" would read as "safe", and a
 * decision-support tool must not tell anyone that.
 *
 * The record is keyed by the generated `RiskLevel`, so a level added to the API
 * is a compile error here rather than a badge with no style.
 */
const RISK_STYLE: Record<RiskLevel, { bars: 1 | 2 | 3; className: string }> = {
  High: { bars: 3, className: 'bg-risk-high/15 text-risk-high border-risk-high/30' },
  Medium: { bars: 2, className: 'bg-risk-medium/15 text-risk-medium border-risk-medium/30' },
  Low: { bars: 1, className: 'bg-risk-low/15 text-risk-low border-risk-low/30' },
};

/**
 * Three bars, as many filled as the level, the rest dimmed.
 *
 * Drawn here rather than taken from the icon set: the set's "low signal" glyph
 * is a dot and a short stroke, which at 12px reads as a comma — and this shape
 * is the cue that has to survive when the hue does not.
 */
function RiskBars({ filled, className }: { filled: 1 | 2 | 3; className?: string }) {
  return (
    <svg viewBox="0 0 16 16" fill="currentColor" aria-hidden className={className}>
      {[0, 1, 2].map((index) => (
        <rect
          key={index}
          x={1.5 + index * 5}
          y={14 - (index + 1) * 4}
          width={3.5}
          height={(index + 1) * 4}
          rx={1}
          opacity={index < filled ? 1 : 0.28}
        />
      ))}
    </svg>
  );
}

interface RiskBadgeProps {
  level: RiskLevel;
  size?: 'sm' | 'md';
  /** Drop the word "risk" where the surrounding label already says it. */
  bare?: boolean;
  className?: string;
}

export function RiskBadge({ level, size = 'md', bare = false, className }: RiskBadgeProps) {
  const { bars, className: style } = RISK_STYLE[level];

  return (
    <span
      title={RISK_TOKENS[level].description}
      className={cn(
        'inline-flex items-center gap-1.5 rounded-md border font-medium',
        size === 'sm' ? 'px-1.5 py-0.5 text-[11px]' : 'px-2 py-0.5 text-xs',
        style,
        className,
      )}
    >
      <RiskBars filled={bars} className={size === 'sm' ? 'size-3' : 'size-3.5'} />
      {RISK_TOKENS[level].label}
      {bare ? <span className="sr-only"> risk</span> : ' risk'}
    </span>
  );
}
