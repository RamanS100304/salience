'use client';

import { useQueryClient } from '@tanstack/react-query';
import * as React from 'react';

import { type TranscriptData } from '@/features/messages/cache';
import { queryKeys } from '@/lib/query/keys';
import type { ActiveModels, Prediction } from '@/types/api';

import { fetchPredictionHistory } from '../api';
import { withAnalysis } from '../cache';
import { modelDrift } from '../staleness';

/**
 * How an analysis result gets onto the screen.
 *
 * One path for every producer — the single-turn button, each batch of a
 * conversation run, a retry — so a result is treated the same however it
 * arrived (ADR-046). It goes into the transcript cache, which is the only place
 * the timeline and the inspector read a turn's analysis from; it does not get a
 * copy of its own.
 */
export function useAnalysisCache(sessionId: string) {
  const client = useQueryClient();
  const transcriptKey = queryKeys.transcript.forSession(sessionId);

  /** Patch a prediction into its turn and refresh whatever it makes out of date. */
  const applyPrediction = React.useCallback(
    (prediction: Prediction) => {
      client.setQueryData<TranscriptData>(transcriptKey, (data) => withAnalysis(data, prediction));

      // The turn's history gained a row. Inactive queries are only marked, so
      // this costs a request only if the history disclosure is open.
      void client.invalidateQueries({
        queryKey: queryKeys.analysis.history(prediction.message_id),
      });

      // A prediction made by models the page has not heard of means the cached
      // "running models" are old, and every analysis since would look stale
      // against them. Refetch — only when they actually disagree.
      const active = client.getQueryData<ActiveModels>(queryKeys.analysis.models());
      if (active && modelDrift(prediction.models, active).length > 0) {
        void client.invalidateQueries({ queryKey: queryKeys.analysis.models() });
      }
    },
    [client, transcriptKey],
  );

  /**
   * Fetch a turn's most recent attempt and patch it in.
   *
   * What a failure or a batch outcome leaves behind: the server holds a row the
   * transcript has not seen, and the cheapest way to see it is one request for
   * that turn's newest prediction — not a refetch of every loaded page.
   * Resolves to the prediction, or `null` when the turn has none.
   */
  const refreshLatest = React.useCallback(
    async (messageId: string, signal?: AbortSignal): Promise<Prediction | null> => {
      const page = await fetchPredictionHistory(messageId, 1, signal, 1);
      const latest = page.items[0] ?? null;
      if (latest) applyPrediction(latest);
      return latest;
    },
    [applyPrediction],
  );

  /** Last resort when patching is not enough: re-read what is loaded. */
  const refetchTranscript = React.useCallback(
    () => client.invalidateQueries({ queryKey: transcriptKey }),
    [client, transcriptKey],
  );

  return { applyPrediction, refreshLatest, refetchTranscript };
}
