'use client';

import { useEffect } from 'react';

/**
 * Bind a global keyboard shortcut.
 *
 * One implementation rather than a `keydown` listener per feature, so every
 * shortcut in the product agrees on the two things that are easy to get wrong:
 *
 * * **The modifier is platform-relative.** `⌘K` on macOS and `Ctrl+K`
 *   everywhere else is the same shortcut, so both are accepted.
 * * **Typing is not a shortcut.** A handler fires while the user is in an input
 *   only when the caller explicitly asks for it — which the command palette
 *   does, because `⌘K` has to work from inside the palette's own search box.
 */
export interface HotkeyOptions {
  /** Require the platform modifier key (⌘ on macOS, Ctrl elsewhere). */
  mod?: boolean;
  shift?: boolean;
  /** Fire even when focus is in a text field. Off by default. */
  allowInFormField?: boolean;
  enabled?: boolean;
}

function isFormField(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (target.isContentEditable) return true;
  return ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName);
}

export function useHotkey(key: string, handler: () => void, options: HotkeyOptions = {}): void {
  const { mod = false, shift = false, allowInFormField = false, enabled = true } = options;

  useEffect(() => {
    if (!enabled) return;

    function onKeyDown(event: KeyboardEvent) {
      if (event.key.toLowerCase() !== key.toLowerCase()) return;
      if (mod !== (event.metaKey || event.ctrlKey)) return;
      if (shift !== event.shiftKey) return;
      if (!allowInFormField && isFormField(event.target)) return;

      // Claim the shortcut: ⌘K is a browser search shortcut in some builds, and
      // an unhandled Escape closes more than the caller intended.
      event.preventDefault();
      handler();
    }

    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [key, handler, mod, shift, allowInFormField, enabled]);
}
