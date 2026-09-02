'use client';

import { useEffect, useState } from 'react';

/**
 * The label for the platform's primary modifier key.
 *
 * Resolved after mount, because the server has no way to know which machine is
 * asking and a guess renders "Ctrl" to a Mac user on first paint. Until then it
 * reports the neutral form, which is also what a keyboard-less device sees.
 */
export function useModifierKeyLabel(): '⌘' | 'Ctrl' {
  const [label, setLabel] = useState<'⌘' | 'Ctrl'>('Ctrl');

  useEffect(() => {
    const platform =
      // `userAgentData` is the modern signal; `platform` is the fallback that
      // still works in Safari and Firefox.
      (navigator as Navigator & { userAgentData?: { platform?: string } }).userAgentData
        ?.platform ??
      navigator.platform ??
      '';
    if (/mac|iphone|ipad|ipod/i.test(platform)) setLabel('⌘');
  }, []);

  return label;
}
