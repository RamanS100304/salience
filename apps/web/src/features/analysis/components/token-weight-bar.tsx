import { TOKEN_TYPE_TOKENS } from '@/lib/design/tokens';
import { cn } from '@/lib/utils';
import type { ExplanationToken, ExplanationTokenType } from '@/types/api';

import { formatWeight, occurrenceLabels, weightLabel } from '../highlight';

/**
 * Every explanation word with its weight, as diverging bars.
 *
 * The axis is the middle: a weight toward risk grows to the right and a
 * protective one to the left, so the sign is a direction as well as a minus
 * sign. The signed number is always printed — the bar is the glance, the number
 * is the information.
 *
 * Sorted by magnitude so the words that mattered most are first, while each row
 * keeps its position in the explainer's own list (`tokenIndex`), which is the
 * key it shares with the highlighter. Words the highlighter could not find in the
 * text (an edited turn) are still listed, marked as such, so the list is always
 * the whole explanation.
 */

const TYPE_TEXT: Record<ExplanationTokenType, string> = {
  risk_driver: 'Risk driver',
  protective: 'Protective factor',
  emotion_driver: 'Emotion driver',
};

interface TokenWeightBarProps {
  tokens: readonly ExplanationToken[];
  /** List positions the highlighter placed in the text. */
  placed: ReadonlySet<number>;
  activeIndex: number | null;
  onActiveChange: (tokenIndex: number | null) => void;
  className?: string;
}

export function TokenWeightBar({
  tokens,
  placed,
  activeIndex,
  onActiveChange,
  className,
}: TokenWeightBarProps) {
  const labels = occurrenceLabels(tokens);
  const rows = tokens
    .map((token, tokenIndex) => ({ token, tokenIndex, occurrence: labels[tokenIndex] ?? null }))
    .sort(
      (a, b) => Math.abs(b.token.weight) - Math.abs(a.token.weight) || a.tokenIndex - b.tokenIndex,
    );

  return (
    <ul aria-label="Word weights" className={cn('space-y-1', className)}>
      {rows.map(({ token, tokenIndex, occurrence }) => {
        const magnitude = Math.min(1, Math.abs(token.weight));
        const negative = token.weight < 0;
        const active = activeIndex === tokenIndex;
        const color = `hsl(var(${TOKEN_TYPE_TOKENS[token.type].variable}))`;

        return (
          <li key={tokenIndex}>
            <button
              type="button"
              onMouseEnter={() => onActiveChange(tokenIndex)}
              onMouseLeave={() => onActiveChange(null)}
              onFocus={() => onActiveChange(tokenIndex)}
              onBlur={() => onActiveChange(null)}
              aria-label={`${token.word}${occurrence ? `, ${occurrence} occurrence` : ''}: ${
                TYPE_TEXT[token.type]
              }, ${weightLabel(token.weight)}, ${formatWeight(token.weight)}${
                placed.has(tokenIndex) ? '' : ', not found in the current text'
              }`}
              className={cn(
                'focus-visible:ring-ring/50 grid w-full grid-cols-[minmax(0,6.5rem)_1fr_3.25rem] items-center gap-3 rounded-md px-2 py-1 text-left transition-colors',
                'hover:bg-accent/40 focus-visible:outline-none focus-visible:ring-2',
                active && 'bg-accent/60',
              )}
            >
              <span className="min-w-0 text-sm">
                <span className="block truncate font-medium">{token.word}</span>
                {occurrence || !placed.has(tokenIndex) ? (
                  <span className="text-muted-foreground block truncate text-[11px] leading-tight">
                    {[occurrence, placed.has(tokenIndex) ? null : 'not in text']
                      .filter(Boolean)
                      .join(' · ')}
                  </span>
                ) : null}
              </span>

              {/* The track: a centre axis, with the fill growing out of it. */}
              <span aria-hidden className="bg-secondary relative h-2 rounded-full">
                <span className="bg-border absolute inset-y-[-2px] left-1/2 w-px" />
                <span
                  className="ease-pulse absolute inset-y-0 rounded-full transition-[width] duration-500"
                  style={{
                    backgroundColor: color,
                    width: `${magnitude * 50}%`,
                    ...(negative ? { right: '50%' } : { left: '50%' }),
                  }}
                />
              </span>

              <span className="text-right font-mono text-xs tabular-nums">
                {formatWeight(token.weight)}
              </span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}
