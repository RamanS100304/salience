'use client';

import * as React from 'react';

/**
 * The current time, as state, so a component can show elapsed seconds.
 *
 * Ticks only while `ticking` is true. Most of the time nothing on screen depends
 * on the clock, and a second-by-second re-render of the whole workspace to keep
 * an unused number fresh would be the most expensive thing on the page.
 *
 * Starts at `0` and takes the real time on mount, rather than reading
 * `Date.now()` during render: the server and the first client render must agree,
 * and they would differ by however long hydration took.
 */
export function useNow(ticking: boolean, intervalMs = 1_000): number {
  const [now, setNow] = React.useState(0);

  React.useEffect(() => {
    setNow(Date.now());
    if (!ticking) return;

    const timer = window.setInterval(() => setNow(Date.now()), intervalMs);
    return () => window.clearInterval(timer);
  }, [ticking, intervalMs]);

  return now;
}

/** Whole seconds from `startedAt` to `now`, never negative, `0` before the first tick. */
export function elapsedSeconds(startedAt: number, now: number): number {
  if (now === 0) return 0;
  return Math.max(0, Math.floor((now - startedAt) / 1_000));
}
