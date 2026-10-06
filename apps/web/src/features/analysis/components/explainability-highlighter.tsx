import * as React from 'react';

import { TOKEN_TYPE_TOKENS } from '@/lib/design/tokens';
import { cn } from '@/lib/utils';
import type { ExplanationToken, ExplanationTokenType } from '@/types/api';

import { formatWeight, highlightStrength, weightLabel, type HighlightResult } from '../highlight';

/**
 * Which words moved the prediction, drawn in the message itself.
 *
 * Hue says *what kind* of influence (`type`), opacity says *how much*
 * (`|weight|`), and an underline style repeats the type as a shape so the
 * encoding survives greyscale and colour-vision deficiency — colour never
 * carries meaning alone (§8.2, frontend invariant 6). A screen reader gets the
 * same information as words after each highlighted run.
 *
 * The placement itself is `placeTokens` (`../highlight.ts`), which is the
 * server's own scan rule. This component only draws what it is given.
 */

/** Underline shape per type — the non-colour cue. */
const TYPE_UNDERLINE: Record<ExplanationTokenType, string> = {
  risk_driver: 'decoration-solid',
  protective: 'decoration-dashed',
  emotion_driver: 'decoration-dotted',
};

const TYPE_ACCESSIBLE_LABEL: Record<ExplanationTokenType, string> = {
  risk_driver: 'raises risk',
  protective: 'lowers risk',
  emotion_driver: 'supports the emotion',
};

function hue(type: ExplanationTokenType, alpha: number): string {
  return `hsl(var(${TOKEN_TYPE_TOKENS[type].variable}) / ${alpha.toFixed(2)})`;
}

interface ExplainabilityHighlighterProps {
  placement: HighlightResult;
  /** The token the pointer or keyboard is on elsewhere (the weight list), by list position. */
  activeIndex: number | null;
  onActiveChange: (tokenIndex: number | null) => void;
  className?: string;
}

export function ExplainabilityHighlighter({
  placement,
  activeIndex,
  onActiveChange,
  className,
}: ExplainabilityHighlighterProps) {
  return (
    <p
      className={cn('whitespace-pre-wrap break-words text-sm leading-7', className)}
      onMouseLeave={() => onActiveChange(null)}
    >
      {placement.segments.map((segment, index) => {
        if (segment.kind === 'plain') {
          return <React.Fragment key={`p-${index}`}>{segment.text}</React.Fragment>;
        }

        const { token, tokenIndex } = segment;
        const active = activeIndex === tokenIndex;

        return (
          <mark
            key={`t-${tokenIndex}`}
            data-token-index={tokenIndex}
            data-active={active || undefined}
            onMouseEnter={() => onActiveChange(tokenIndex)}
            style={{
              backgroundColor: hue(token.type, highlightStrength(token.weight)),
              textDecorationColor: hue(token.type, 0.9),
            }}
            className={cn(
              'text-foreground rounded-sm px-0.5 underline decoration-2 underline-offset-4',
              'transition-shadow duration-150',
              TYPE_UNDERLINE[token.type],
              active && 'ring-foreground/60 ring-2',
            )}
          >
            {segment.text}
            <span className="sr-only">
              {' '}
              ({TYPE_ACCESSIBLE_LABEL[token.type]}, {weightLabel(token.weight)},{' '}
              {formatWeight(token.weight)})
            </span>
          </mark>
        );
      })}
    </p>
  );
}

/** What the three hues and underline shapes mean, and that brightness is strength. */
export function HighlightLegend({ className }: { className?: string }) {
  const types = Object.keys(TOKEN_TYPE_TOKENS) as ExplanationTokenType[];

  return (
    <ul
      aria-label="Highlight legend"
      className={cn('text-muted-foreground flex flex-wrap gap-x-4 gap-y-1.5 text-xs', className)}
    >
      {types.map((type) => (
        <li key={type} className="inline-flex items-center gap-1.5">
          <span
            aria-hidden
            style={{
              backgroundColor: hue(type, 0.45),
              textDecorationColor: hue(type, 0.9),
            }}
            className={cn('h-3.5 w-5 rounded-sm underline decoration-2', TYPE_UNDERLINE[type])}
          />
          {TOKEN_TYPE_TOKENS[type].label}
        </li>
      ))}
      <li className="text-muted-foreground/80">Brighter means a stronger weight.</li>
    </ul>
  );
}

export type { ExplanationToken };
