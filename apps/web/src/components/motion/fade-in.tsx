'use client';

import { motion } from 'framer-motion';

import { MOTION } from '@/lib/design/tokens';

interface FadeInProps {
  children: React.ReactNode;
  /** Seconds to wait before starting. Use with an index to stagger a list. */
  delay?: number;
  className?: string;
}

/**
 * The product's single entrance animation.
 *
 * One shared primitive rather than per-component `initial`/`animate` props, so
 * every element on a page enters with the same curve and duration. Framer Motion
 * honours `prefers-reduced-motion` automatically via `MotionConfig` defaults,
 * and `globals.css` collapses the durations as a second line of defence.
 */
export function FadeIn({ children, delay = 0, className }: FadeInProps) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: MOTION.page, delay, ease: MOTION.ease }}
      className={className}
    >
      {children}
    </motion.div>
  );
}
