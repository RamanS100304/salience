'use client';

import { useReducedMotionConfig } from 'framer-motion';

/**
 * How a chart animates its entry: 400 ms (§8.2's chart-entry token), or not at
 * all when the reader has asked for reduced motion.
 *
 * Recharts runs its own animations and knows nothing of Framer Motion, so the
 * one `MotionConfig reducedMotion="user"` in `app/providers.tsx` would not reach
 * it on its own (frontend invariant 12). `useReducedMotionConfig` reads that
 * same config, so every chart obeys the one switch every other animation obeys.
 */
export function useChartMotion() {
  const reduced = useReducedMotionConfig() ?? false;
  return {
    isAnimationActive: !reduced,
    animationDuration: 400,
    animationEasing: 'ease-out' as const,
  };
}
