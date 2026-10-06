'use client';

import { useCallback, useSyncExternalStore } from 'react';

/**
 * Whether a CSS media query currently matches.
 *
 * `useSyncExternalStore` rather than state set in an effect, so the value is
 * correct on the render that reads it and cannot tear. The server snapshot is
 * `false`: the markup that is sent is the narrow one, and a wide screen
 * upgrades after hydration without a mismatch warning — React reconciles
 * against the server snapshot first, then re-renders with the real one.
 */
export function useMediaQuery(query: string): boolean {
  const subscribe = useCallback(
    (onChange: () => void) => {
      const list = window.matchMedia(query);
      list.addEventListener('change', onChange);
      return () => list.removeEventListener('change', onChange);
    },
    [query],
  );

  const getSnapshot = useCallback(() => window.matchMedia(query).matches, [query]);

  return useSyncExternalStore(subscribe, getSnapshot, () => false);
}
