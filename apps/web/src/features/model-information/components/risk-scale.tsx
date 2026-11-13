import { cn } from '@/lib/utils';
import type { RiskLevel } from '@/types/api';

import { type BandRange, formatScore } from '../format';

const SEGMENT: Record<RiskLevel, string> = {
  Low: 'bg-risk-low/70',
  Medium: 'bg-risk-medium/70',
  High: 'bg-risk-high/80',
};

/**
 * The 0–1 risk score as one bar, cut where the model card draws its two lines.
 *
 * Drawn to scale, so a reader sees at a glance how narrow High is and how wide
 * Medium is: the lines were set to miss as few people as possible. The two
 * cut-offs are labelled above the bar and the ends below it, so the labels near
 * 1 never collide. Decorative: the same ranges are written out in words beside
 * it, which is what a screen reader reads (`aria-hidden`).
 */
export function RiskScale({ ranges }: { ranges: readonly BandRange[] }) {
  const ascending = [...ranges].sort((a, b) => a.from - b.from);
  const cuts = ascending.slice(1).map((range) => range.from);

  return (
    <div aria-hidden className="select-none pb-1 pt-6">
      <div className="relative">
        {cuts.map((cut) => (
          <span
            key={cut}
            className="text-muted-foreground absolute -top-5 -translate-x-1/2 font-mono text-[11px] tabular-nums"
            style={{ left: `${cut * 100}%` }}
          >
            {formatScore(cut)}
          </span>
        ))}
        <div className="border-border flex h-3 overflow-hidden rounded-full border">
          {ascending.map((range) => (
            <div
              key={range.level}
              className={cn(SEGMENT[range.level], 'h-full')}
              style={{ width: `${(range.to - range.from) * 100}%` }}
            />
          ))}
        </div>
        {cuts.map((cut) => (
          <span
            key={`tick-${cut}`}
            className="bg-foreground/60 absolute -top-1 h-5 w-px"
            style={{ left: `${cut * 100}%` }}
          />
        ))}
      </div>
      <div className="text-muted-foreground mt-1.5 flex justify-between font-mono text-[11px] tabular-nums">
        <span>0</span>
        <span>1</span>
      </div>
    </div>
  );
}
