'use client';

import * as React from 'react';

import { notify } from '@/lib/toast';

import { analyseMessage } from '../api';
import { type AnalyseFailure, describeAnalyseFailure } from '../errors';
import { useAnalysisCache } from './use-analysis-cache';

/**
 * Analyse single turns, any number at once.
 *
 * Tracks what the transcript cannot: which turns have a request in flight *from
 * this tab*, since when, and what the last failure was. A turn being analysed
 * has no `PENDING` row in the cache until the response says it is done — the
 * request is synchronous (ADR-003) — so without this the button would do
 * nothing visible for the two seconds it takes.
 *
 * It is a hand-rolled map rather than one `useMutation`, because a mutation hook
 * tracks only its latest call: analysing turn 3 and then turn 5 would make turn
 * 3 look idle while its request was still running.
 */
export interface TurnRuns {
  /** `messageId → Date.now()` when the request left. */
  readonly running: ReadonlyMap<string, number>;
  readonly failures: ReadonlyMap<string, AnalyseFailure>;
  analyse: (messageId: string) => Promise<void>;
  dismissFailure: (messageId: string) => void;
}

function without<V>(map: ReadonlyMap<string, V>, key: string): ReadonlyMap<string, V> {
  if (!map.has(key)) return map;
  const next = new Map(map);
  next.delete(key);
  return next;
}

export function useAnalyseMessage(sessionId: string): TurnRuns {
  const { applyPrediction, refreshLatest } = useAnalysisCache(sessionId);

  const [running, setRunning] = React.useState<ReadonlyMap<string, number>>(new Map());
  const [failures, setFailures] = React.useState<ReadonlyMap<string, AnalyseFailure>>(new Map());

  // A ref as well as state: two clicks in one frame both see the same `running`
  // state, and the second must not start a second request.
  const inFlight = React.useRef(new Set<string>());

  const analyse = React.useCallback(
    async (messageId: string) => {
      if (inFlight.current.has(messageId)) return;
      inFlight.current.add(messageId);

      setRunning((current) => new Map(current).set(messageId, Date.now()));
      setFailures((current) => without(current, messageId));

      try {
        const { prediction, ran } = await analyseMessage(messageId);
        applyPrediction(prediction);
        if (!ran) {
          notify.info(
            'Already analysed',
            'The current models have already analysed this message, so nothing was run.',
          );
        }
      } catch (error) {
        const failure = describeAnalyseFailure(error);
        setFailures((current) => new Map(current).set(messageId, failure));

        if (failure.refreshAttempt) {
          // Best effort: if even this fails, the turn keeps what it last showed
          // and the failure above still explains why.
          await refreshLatest(messageId).catch(() => undefined);
        }
      } finally {
        inFlight.current.delete(messageId);
        setRunning((current) => without(current, messageId));
      }
    },
    [applyPrediction, refreshLatest],
  );

  const dismissFailure = React.useCallback((messageId: string) => {
    setFailures((current) => without(current, messageId));
  }, []);

  return { running, failures, analyse, dismissFailure };
}
