'use client';

import * as React from 'react';

import type { TranscriptMessage } from '@/types/api';

import { useAnalysis } from '../context';
import type { AnalyseFailure } from '../errors';
import { isAnalysable, turnAnalysis, type TurnAnalysis } from '../status';
import { elapsedSeconds } from './use-now';

/**
 * Everything a component needs to draw one turn's analysis.
 *
 * Combines the two places a turn can be "being analysed": this tab's own request
 * (which has no row yet) and a `PENDING` row someone else started. A row and the
 * inspector both call this, so they cannot disagree about whether a turn is
 * busy.
 */
export interface TurnState {
  readonly analysis: TurnAnalysis;
  /** An analysis of this turn is in flight — from this tab or anyone's. */
  readonly busy: boolean;
  /** Whole seconds since it started; `0` when not busy. */
  readonly elapsed: number;
  /** The last failure this tab saw for the turn, until it is dismissed or retried. */
  readonly failure: AnalyseFailure | null;
  /** Whether the viewer may run an analysis on this turn at all. */
  readonly canAnalyse: boolean;
  readonly analyse: () => void;
  readonly dismissFailure: () => void;
}

export function useTurnState(message: TranscriptMessage): TurnState {
  const { activeModels, now, runs, canAnalyse } = useAnalysis();
  const { analyse: run, dismissFailure: dismiss } = runs;

  const analysis = React.useMemo(
    () => turnAnalysis(message, activeModels, now),
    [message, activeModels, now],
  );

  const localStart = runs.running.get(message.id) ?? null;
  const remoteStart = analysis.kind === 'running' ? analysis.startedAt : null;
  const startedAt = localStart ?? remoteStart;

  const analyse = React.useCallback(() => void run(message.id), [run, message.id]);
  const dismissFailure = React.useCallback(() => dismiss(message.id), [dismiss, message.id]);

  return {
    analysis,
    busy: startedAt !== null,
    elapsed: startedAt === null ? 0 : elapsedSeconds(startedAt, now),
    failure: runs.failures.get(message.id) ?? null,
    canAnalyse: canAnalyse && isAnalysable(message.speaker),
    analyse,
    dismissFailure,
  };
}
