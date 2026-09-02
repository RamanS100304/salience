'use client';

import { useEffect, useState } from 'react';

/**
 * Whether the component has hydrated.
 *
 * Needed wherever the correct output depends on something the server cannot
 * know — the resolved theme, the user's platform, the width of the viewport.
 * Rendering that value before hydration produces a mismatch; rendering a
 * neutral placeholder until this returns `true` does not.
 */
export function useMounted(): boolean {
  const [mounted, setMounted] = useState(false);
  useEffect(() => setMounted(true), []);
  return mounted;
}
