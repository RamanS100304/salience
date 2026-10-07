/**
 * The sequential scale shared by the activity heatmap and the transition
 * matrix: one hue (the brand indigo), five steps, more is stronger.
 *
 * The steps are the hue at fixed opacities over the card surface, so the scale
 * is monotonic in lightness in both themes by construction: brighter for more
 * on the dark surface, darker for more on the light one. Measured for M6 (the
 * module record has the table): every step is 1.1–4.2:1 against the surface in
 * order, and the theme's foreground text stays at 5.4:1 or better on every
 * step, so a number printed inside a cell always reads.
 *
 * The risk and emotion hues are deliberately not used here. A count is a
 * magnitude, not a risk level, and a reader should not see a red cell and read
 * "High".
 */

export type IntensityLevel = 0 | 1 | 2 | 3 | 4 | 5;

/** Tailwind classes per level. 0 is "none": the surface, with a hairline. */
export const INTENSITY_CLASSES: Record<IntensityLevel, string> = {
  0: 'bg-muted/40',
  1: 'bg-primary/[0.14]',
  2: 'bg-primary/30',
  3: 'bg-primary/[0.48]',
  4: 'bg-primary/[0.66]',
  5: 'bg-primary/[0.85]',
};

export const INTENSITY_STEPS = 5;

/**
 * A count's level against the largest count on the same chart.
 *
 * Linear in the count, so twice as many is visibly more, and any non-zero count
 * is at least level 1: a day with one turn is not a day with none.
 */
export function intensity(count: number, max: number): IntensityLevel {
  if (count <= 0 || max <= 0) return 0;
  const level = Math.ceil((count / max) * INTENSITY_STEPS);
  return Math.min(Math.max(level, 1), INTENSITY_STEPS) as IntensityLevel;
}

/**
 * The counts each level covers, for the scale's legend: "1–2", "3–4", … "9–10".
 * Empty when there is nothing to scale.
 */
export function intensityLegend(max: number): { level: IntensityLevel; label: string }[] {
  if (max <= 0) return [];
  const legend: { level: IntensityLevel; label: string }[] = [];
  for (let level = 1; level <= INTENSITY_STEPS; level += 1) {
    const low = Math.floor(((level - 1) * max) / INTENSITY_STEPS) + 1;
    const high = Math.floor((level * max) / INTENSITY_STEPS);
    if (high < low) continue;
    legend.push({
      level: level as IntensityLevel,
      label: low === high ? String(low) : `${low}–${high}`,
    });
  }
  return legend;
}
