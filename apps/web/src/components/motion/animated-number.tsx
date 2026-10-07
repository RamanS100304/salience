'use client';

import { animate, useReducedMotion } from 'framer-motion';
import { useEffect, useRef, useState } from 'react';

import { MOTION } from '@/lib/design/tokens';
import { formatConfidence, formatNumber } from '@/lib/format';

/**
 * A number that moves from its old value to its new one when it changes.
 *
 * Used on KPI cards, where a range change should be seen to move the figures.
 * Three rules keep it honest and out of the way:
 *
 * * **The first paint is the true value.** The server renders it, and nothing
 *   counts up from 0 on load. Until M6 the cards counted up from 0 after
 *   hydration, so the HTML said "High-risk messages 0" until JavaScript ran,
 *   and a slow load showed a false 0 beside "of 15 subject turns". On a
 *   decision-support screen a number that is briefly wrong is wrong.
 * * It respects `prefers-reduced-motion` and jumps to the new value at once —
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
  const [display, setDisplay] = useState(value);
  // What is on screen now: where the next change starts from, even when it
  // interrupts one still in flight.
  const shown = useRef(value);

  useEffect(() => {
    if (shown.current === value) return;
    if (reducedMotion) {
      shown.current = value;
      setDisplay(value);
      return;
    }

    const controls = animate(shown.current, value, {
      duration: MOTION.chart,
      ease: MOTION.ease,
      onUpdate: (latest) => {
        shown.current = latest;
        setDisplay(latest);
      },
    });

    return () => controls.stop();
  }, [value, reducedMotion]);

  // aria-live is deliberately absent: announcing every intermediate frame would
  // flood a screen reader. The final value is read when the card is reached.
  return <span className={className}>{render(display, format, precision)}</span>;
}
