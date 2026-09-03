import type { Emotion, EmotionValence, RiskLevel } from '@salience/contracts';

/**
 * The visual vocabulary of Salience.
 *
 * Every colour the product uses to encode meaning is declared here once and
 * consumed through a CSS variable. Components never hard-code a hex value: a
 * risk colour that appears in three components and a chart is a colour that
 * will eventually disagree with itself in one of them.
 *
 * The records below are keyed by the union types generated from the API schema,
 * so if the backend ever adds a risk level or an emotion, this file stops
 * compiling until the palette covers it (ADR-015).
 */

export interface ColorToken {
  /** Tailwind-consumable CSS variable, e.g. `hsl(var(--emotion-despair))`. */
  readonly variable: string;
  /** Reference value. Used by the PDF renderer, which has no CSS context. */
  readonly hex: string;
  /** Text shown to the user. Colour alone never carries meaning (§8.2). */
  readonly label: string;
}

export interface RiskToken extends ColorToken {
  /** Ordinal score, identical to `RISK_SCORE` in the API. */
  readonly score: number;
  readonly description: string;
}

export interface EmotionToken extends ColorToken {
  readonly valence: EmotionValence;
}

// ------------------------------------------------------------------ risk ---
export const RISK_TOKENS: Record<RiskLevel, RiskToken> = {
  High: {
    variable: '--risk-high',
    hex: '#F43F5E',
    label: 'High',
    score: 3,
    description: 'Strong distress signal. Prioritise for human review.',
  },
  Medium: {
    variable: '--risk-medium',
    hex: '#F59E0B',
    label: 'Medium',
    score: 2,
    description: 'Elevated distress signal.',
  },
  Low: {
    variable: '--risk-low',
    hex: '#10B981',
    label: 'Low',
    score: 1,
    description: 'No strong distress signal detected.',
  },
};

/** Highest risk first — the order every legend, filter, and axis should use. */
export const RISK_ORDER: readonly RiskLevel[] = ['High', 'Medium', 'Low'];

// --------------------------------------------------------------- emotion ---
/**
 * Eight hues, separated in both hue angle and lightness so the scale survives
 * greyscale printing and the three common colour-vision deficiencies. Fear sits
 * a full 25° from Anxiety rather than merely a shade lighter, because those two
 * are the pair most often confused when they appear adjacent in a donut chart.
 */
export const EMOTION_TOKENS: Record<Emotion, EmotionToken> = {
  Despair: { variable: '--emotion-despair', hex: '#7C3AED', label: 'Despair', valence: 'negative' },
  Anxiety: { variable: '--emotion-anxiety', hex: '#F59E0B', label: 'Anxiety', valence: 'negative' },
  Anger: { variable: '--emotion-anger', hex: '#EF4444', label: 'Anger', valence: 'negative' },
  Sadness: { variable: '--emotion-sadness', hex: '#3B82F6', label: 'Sadness', valence: 'negative' },
  Fear: { variable: '--emotion-fear', hex: '#D946EF', label: 'Fear', valence: 'negative' },
  Hope: { variable: '--emotion-hope', hex: '#10B981', label: 'Hope', valence: 'positive' },
  Neutral: { variable: '--emotion-neutral', hex: '#71717A', label: 'Neutral', valence: 'neutral' },
  Joy: { variable: '--emotion-joy', hex: '#22D3EE', label: 'Joy', valence: 'positive' },
};

/** Declaration order: most severe first, neutral last. */
export const EMOTION_ORDER: readonly Emotion[] = [
  'Despair',
  'Anxiety',
  'Anger',
  'Sadness',
  'Fear',
  'Hope',
  'Joy',
  'Neutral',
];

// ------------------------------------------------------ explainability ---
/** Hues for token weights in the explainability highlighter (§7.6). */
export const TOKEN_TYPE_TOKENS = {
  risk_driver: { variable: '--risk-high', hex: '#F43F5E', label: 'Risk driver' },
  protective: { variable: '--emotion-hope', hex: '#10B981', label: 'Protective factor' },
  emotion_driver: { variable: '--emotion-despair', hex: '#7C3AED', label: 'Emotion driver' },
} as const satisfies Record<string, ColorToken>;

// ------------------------------------------------------------- helpers ---
export function riskColor(level: RiskLevel): string {
  return `hsl(var(${RISK_TOKENS[level].variable}))`;
}

export function emotionColor(emotion: Emotion): string {
  return `hsl(var(${EMOTION_TOKENS[emotion].variable}))`;
}

/** Ordered hex list for chart libraries, which cannot resolve CSS variables. */
export const EMOTION_CHART_COLORS: readonly string[] = EMOTION_ORDER.map(
  (emotion) => EMOTION_TOKENS[emotion].hex,
);

/** Motion durations, in seconds, matching the design system table in §8.2. */
export const MOTION = {
  ui: 0.15,
  page: 0.3,
  chart: 0.4,
  ease: [0.16, 1, 0.3, 1],
} as const;
