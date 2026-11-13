import type { RiskBand } from '@/types/api';

/**
 * Plain-language wording for the Model information page (M9).
 *
 * The page is read by clinicians, so a share is written as a natural frequency
 * ("9 in 10"), never as a percentage, and a score as the number the model card
 * holds, always to two places so the lines line up when read down a list.
 */

/** A cut-off on the 0–1 scale, to two places: 0.2 → "0.20". */
export function formatScore(value: number): string {
  return value.toFixed(2);
}

/**
 * A share as a natural frequency: 0.9 → "9 in 10", 0.97 → "97 in 100",
 * 0.905 → "about 91 in 100", 1 → "all".
 */
export function formatShare(share: number): string {
  if (share >= 1) return 'all';
  const tenths = share * 10;
  if (Math.abs(tenths - Math.round(tenths)) < 1e-9) return `${Math.round(tenths)} in 10`;
  const hundredths = share * 100;
  const rounded = Math.round(hundredths);
  return Math.abs(hundredths - rounded) < 1e-9 ? `${rounded} in 100` : `about ${rounded} in 100`;
}

export interface BandRange {
  readonly level: 'High' | 'Medium' | 'Low';
  /** Inclusive lower edge. */
  readonly from: number;
  /** Exclusive upper edge; 1 for High. */
  readonly to: number;
  /** "0.95 or more", "0.18 up to 0.95", "below 0.18". */
  readonly words: string;
  /** Share of at-risk messages at this level or above when the line was chosen. */
  readonly catches: number | null;
}

/** The three ratings as ranges of the score, highest first, from the card's two lines. */
export function riskRanges(bands: readonly RiskBand[]): BandRange[] {
  const high = bands.find((band) => band.level === 'High');
  const medium = bands.find((band) => band.level === 'Medium');
  if (!high || !medium) throw new Error('A description has a High and a Medium line');
  return [
    {
      level: 'High',
      from: high.cutoff,
      to: 1,
      words: `${formatScore(high.cutoff)} or more`,
      catches: high.catches ?? null,
    },
    {
      level: 'Medium',
      from: medium.cutoff,
      to: high.cutoff,
      words: `${formatScore(medium.cutoff)} up to ${formatScore(high.cutoff)}`,
      catches: medium.catches ?? null,
    },
    {
      level: 'Low',
      from: 0,
      to: medium.cutoff,
      words: `below ${formatScore(medium.cutoff)}`,
      catches: null,
    },
  ];
}

/**
 * What a rating's line caught, in a sentence, or null when there is nothing
 * true to say. High says where it was measured when the notes say so; Medium
 * counts itself together with High, because its line catches both.
 */
export function catchSentence(
  range: BandRange,
  measuredOn: string | null | undefined,
): string | null {
  if (range.level === 'Low') return 'Below both lines.';
  if (range.catches === null) return null;
  const share = formatShare(range.catches);
  if (range.level === 'Medium') return `Together with High, this line caught ${share} of them.`;
  return measuredOn
    ? `On ${measuredOn}, this line caught ${share} at-risk messages.`
    : `When this line was set, it caught ${share} at-risk messages.`;
}
