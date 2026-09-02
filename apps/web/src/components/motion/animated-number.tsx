'use client';

import { animate, useReducedMotion } from 'framer-motion';
import { useEffect, useRef, useState } from 'react';

import { MOTION } from '@/lib/design/tokens';

/**
 * A number that counts up to its value on first paint.
 *
 * Used on KPI cards, where the count-up is what makes a dashboard feel alive
 * rather than printed. Two rules keep it from becoming an annoyance:
 *
 * * It respects `prefers-reduced-motion` and renders the final value at once —
 *   an animated number is exactly the kind of motion that triggers vestibular
 *   symptoms.
 * * It formats through a caller-supplied formatter, so an animated value is
 *   never rendered with different precision than the same number elsewhere.
 */
interface AnimatedNumberProps {
  value: number;
  /** Applied to every intermediate frame as well as the final value. */
  format?: (value: number) => string;
  className?: string;
}

export function AnimatedNumber({
  value,
  format = (n) => Math.round(n).toLocaleString('en-GB'),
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
  return <span className={className}>{format(display)}</span>;
}
