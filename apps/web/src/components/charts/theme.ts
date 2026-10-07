import { EMOTION_TOKENS, RISK_TOKENS } from '@/lib/design/tokens';
import type { Emotion, RiskLevel } from '@/types/api';

/**
 * Chart colours, as CSS variables, so a chart follows the theme like every
 * other surface (frontend invariant 5). SVG presentation attributes accept
 * `var()`, which is what lets Recharts take these strings directly.
 *
 * The accent is the brand indigo, used for the one series a chart is about
 * (the moving average, mean confidence, risk by turn): emphasis, not identity.
 * Everything that is context — individual bucket means, axes, gridlines — is
 * in the muted inks, so the data is the only loud thing on the card.
 */
export const CHART_COLORS = {
  accent: 'hsl(var(--primary))',
  accentWash: 'hsl(var(--primary) / 0.12)',
  context: 'hsl(var(--muted-foreground))',
  grid: 'hsl(var(--border))',
  axis: 'hsl(var(--muted-foreground))',
  /** The card behind the plot: the colour of the gaps and rings that separate marks. */
  surface: 'hsl(var(--card))',
} as const;

export function riskColor(level: RiskLevel): string {
  return `hsl(var(${RISK_TOKENS[level].variable}))`;
}

export function emotionColor(emotion: Emotion): string {
  return `hsl(var(${EMOTION_TOKENS[emotion].variable}))`;
}

/** Axis text: small, muted, never the data colour. */
export const AXIS_TICK = { fill: CHART_COLORS.axis, fontSize: 12 } as const;

/** Marks per the chart specs: 2px lines, 8px markers, a 2px surface ring. */
export const MARKS = {
  line: 2,
  markerRadius: 4,
  ring: 2,
  maxBarSize: 24,
} as const;

/**
 * The plot heights, fixed so a card never changes size when its data or its
 * chart code arrives. The lazy placeholders use the same numbers.
 */
export const PLOT_HEIGHT = {
  line: 240,
  donut: 200,
} as const;
