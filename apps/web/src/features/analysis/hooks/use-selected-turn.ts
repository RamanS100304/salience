'use client';

import { usePathname, useSearchParams } from 'next/navigation';
import * as React from 'react';

import { parseTurnParam } from '../selection';

const PARAM = 'turn';

/**
 * The selected turn, kept in `?turn=<sequence_no>`.
 *
 * Read from the router's search params and written with `history.replaceState`.
 * Next.js integrates `replaceState`: `useSearchParams` updates, so this hook has
 * one source of truth and no state of its own to drift from the address bar — but
 * no navigation happens, so no server component re-renders and the transcript
 * does not re-fetch to move a highlight. `replace` rather than `push` because
 * stepping through twenty turns should not leave twenty entries for the Back
 * button to wade through.
 */
export function useSelectedTurn() {
  const params = useSearchParams();
  const pathname = usePathname();
  const sequence = parseTurnParam(params.get(PARAM));

  const select = React.useCallback(
    (next: number | null) => {
      const query = new URLSearchParams(window.location.search);
      if (next === null) query.delete(PARAM);
      else query.set(PARAM, String(next));

      const search = query.toString();
      // `null`, not `window.history.state`. The router marks entries it owns
      // with `__NA`, and its patched `replaceState` hands any call that carries
      // that marker straight to the browser without telling `useSearchParams`:
      // the address bar would change and the selection would not. Passing
      // nothing makes it treat this as an external update and re-sync, and it
      // restores its own marker on the entry itself.
      window.history.replaceState(null, '', search ? `${pathname}?${search}` : pathname);
    },
    [pathname],
  );

  return { sequence, select };
}
