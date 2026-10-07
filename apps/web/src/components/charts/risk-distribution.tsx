import { riskColor } from '@/components/charts/theme';
import { RiskBadge } from '@/components/shared/risk-badge';
import { formatConfidence, formatNumber } from '@/lib/format';
import type { RiskCount } from '@/types/api';

/**
 * How the analysed turns split across the three levels: one row per level,
 * High to Low, each with the level's badge (word and three-bar glyph), a thin
 * bar of its share, and the count and share as text.
 *
 * The bar is the only place the hue appears, and it is never alone: the word is
 * beside it, and the numbers are printed. This is a list rather than a plot, so
 * it needs no table view of its own — it is one.
 */
export function RiskDistribution({ distribution }: { distribution: readonly RiskCount[] }) {
  return (
    <ul className="space-y-3">
      {distribution.map((row) => (
        <li key={row.level} className="grid grid-cols-[5.5rem_1fr_auto] items-center gap-3">
          <RiskBadge level={row.level} size="sm" />
          <span className="bg-muted/60 relative h-2 overflow-hidden rounded-full" aria-hidden>
            <span
              className="absolute inset-y-0 left-0 rounded-full"
              style={{
                width: `${Math.max(row.share * 100, row.count ? 2 : 0)}%`,
                backgroundColor: riskColor(row.level),
              }}
            />
          </span>
          <span className="text-right text-sm tabular-nums">
            <span className="font-medium">{formatNumber(row.count)}</span>
            <span className="text-muted-foreground ml-1.5 text-xs">
              {formatConfidence(row.share)}
            </span>
          </span>
        </li>
      ))}
    </ul>
  );
}
