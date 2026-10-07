'use client';

import { animate, useReducedMotion } from 'framer-motion';
import { useEffect, useRef, useState } from 'react';

import { MOTION } from '@/lib/design/tokens';
import { formatConfidence, formatNumber } from '@/lib/format';

/**
 * A number that counts up to its value on first paint.
 *
 * Used on KPI cards, where the count-up is what makes a dashboard feel alive
 * rather than printed. Two rules keep it from becoming an annoyance:
 *
 * * It respects `prefers-reduced-motion` and renders the final value at once —
 *   an animated number is exactly the kind of motion that triggers vestibular
 *   symptoms.
 * * It formats through `lib/format`, the formatters every table and chart
 *   uses, so an animated value is never rendered with different precision
 *   than the same number elsewhere.
 *
 * The format is named, not passed as a function (M6). This is a Client
 * Component rendered from Server Components, and a function cannot cross that
 * boundary: the first Server Component to pass a numeric value — M6's
 * dashboard — failed to render with "Functions cannot be passed directly to
 * Client Components". M2's dashboard only ever passed an em dash, so it never
 * reached this path.
 */
export type NumberFormat = 'number' | 'percent';

interface AnimatedNumberProps {
  value: number;
  /** Applied to every intermediate frame as well as the final value. */
  format?: NumberFormat;
  /** Fractional digits for `percent`. Whole numbers are always rounded. */
  precision?: number;
  className?: string;
}

function render(value: number, format: NumberFormat, precision: number): string {
  return format === 'percent'
    ? formatConfidence(value, precision)
    : formatNumber(Math.round(value));
}

export function AnimatedNumber({
  value,
  format = 'number',
  precision = 0,
  className,
}: AnimatedNumberProps) {
  const reducedMotion = useReducedMotion();
  const [display, setDisplay] = useState(() => (reducedMotion ? value : 0));
  const previous = useRef(reducedMotion ? value : 0);

  useEffect(() => {
    if (reducedMotion) {
      setDisplay(value);
      previous.current = value;
      return;
    }

    const controls = animate(previous.current, value, {
      duration: MOTION.chart,
      ease: MOTION.ease,
      onUpdate: (latest) => setDisplay(latest),
      onComplete: () => {
        previous.current = value;
      },
    });

    return () => controls.stop();
  }, [value, reducedMotion]);

  // aria-live is deliberately absent: announcing every intermediate frame would
  // flood a screen reader. The final value is read when the card is reached.
  return <span className={className}>{render(display, format, precision)}</span>;
}
