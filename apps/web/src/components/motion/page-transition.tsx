'use client';

import { motion } from 'framer-motion';
import { usePathname } from 'next/navigation';

import { MOTION } from '@/lib/design/tokens';

/**
 * The transition between pages inside the shell.
 *
 * Keyed on the pathname, so each navigation mounts a fresh element and fades it
 * in. Deliberately entrance-only: an exit animation requires holding the old
 * page in the tree while the new one streams in, which with React Server
 * Components means delaying content that is already available. A 300ms delay to
 * animate something away is a worse product than a 0ms swap.
 *
 * Framer Motion honours `prefers-reduced-motion`, and `globals.css` collapses
 * the duration as a second line of defence.
 */
export function PageTransition({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();

  return (
    <motion.div
      key={pathname}
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: MOTION.page, ease: MOTION.ease }}
    >
      {children}
    </motion.div>
  );
}
