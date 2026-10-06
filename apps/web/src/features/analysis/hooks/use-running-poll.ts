'use client';

import { useQueryClient } from '@tanstack/react-query';
import * as React from 'react';

import { queryKeys } from '@/lib/query/keys';

/**
 * While something on the page is being analysed that this tab did not start,
 * re-read the transcript every few seconds so the result appears on its own.
 *
 * The cases are other people's: a colleague analysing a turn in the same
 * conversation, a second tab, or this tab's own request that timed out while the
 * server carried on. A turn this tab is analysing is *not* a case — its response
 * patches the cache the moment it arrives — which is why `enabled` is false
 * while any local request is in flight, and why a batch run does not trigger it.
 *
 * Stops by itself. `enabled` goes false when no `PENDING` row is younger than the
 * server's five-minute timeout (`hasRunningAnalysis`), so a row that never
 * finishes cannot keep this page polling for ever.
 */
export function useRunningPoll(sessionId: string, enabled: boolean, intervalMs = 3_000): void {
  const client = useQueryClient();

  React.useEffect(() => {
    if (!enabled) return;

    const timer = window.setInterval(() => {
      void client.invalidateQueries({ queryKey: queryKeys.transcript.forSession(sessionId) });
    }, intervalMs);

    return () => window.clearInterval(timer);
  }, [client, sessionId, enabled, intervalMs]);
}
