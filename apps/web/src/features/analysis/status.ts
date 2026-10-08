import type {
  ActiveModels,
  AnalysisResult,
  Prediction,
  PredictionError,
  RiskLevel,
  Speaker,
  TranscriptMessage,
} from '@/types/api';

import { type ModelDrift, modelDrift, textEditedSince } from './staleness';

/**
 * What the interface should say about one turn's analysis.
 *
 * Every component that draws a turn — the timeline row, the inspector, the
 * toolbar's counts — asks this one function, so "is this turn analysed?" has one
 * answer. The alternative is each of them reading `analysis.status` and
 * disagreeing about what a `PENDING` row older than the server's timeout means.
 *
 * It is a discriminated union rather than a bag of booleans so that a component
 * can only reach `result` after proving the state is `ready`, and so adding a
 * state later is a compile error in every place that switches on it.
 */

/**
 * How long the server lets an attempt stay `PENDING` before it treats the row as
 * abandoned (`PENDING_TIMEOUT`, `analysis_service.py`). Mirrored here so the
 * interface stops showing a spinner for something the server has already given
 * up on; asking for the analysis again is what reaps it.
 */
export const PENDING_ABANDONED_AFTER_MS = 5 * 60_000;

export type TurnAnalysis =
  /** Only the subject's own turns are analysed (`MESSAGE_NOT_ANALYSABLE`). */
  | { readonly kind: 'not_analysable'; readonly speaker: Speaker }
  | { readonly kind: 'unanalysed' }
  | { readonly kind: 'running'; readonly prediction: Prediction; readonly startedAt: number }
  /** `PENDING` for longer than the server waits. Analysing again replaces it. */
  | { readonly kind: 'stalled'; readonly prediction: Prediction; readonly startedAt: number }
  | {
      readonly kind: 'failed';
      readonly prediction: Prediction;
      readonly error: PredictionError | null;
    }
  | {
      readonly kind: 'ready';
      readonly prediction: Prediction;
      readonly result: AnalysisResult;
      /** Models that have changed since; empty when the analysis is current. */
      readonly drift: readonly ModelDrift[];
      /** The text was edited after the attempt began. */
      readonly textEdited: boolean;
    };

export type TurnAnalysisKind = TurnAnalysis['kind'];

export function isAnalysable(speaker: Speaker): boolean {
  return speaker === 'SUBJECT';
}

export function turnAnalysis(
  message: TranscriptMessage,
  active: ActiveModels | undefined,
  now: number,
): TurnAnalysis {
  if (!isAnalysable(message.speaker)) return { kind: 'not_analysable', speaker: message.speaker };

  const prediction = message.analysis;
  if (!prediction) return { kind: 'unanalysed' };

  switch (prediction.status) {
    case 'PENDING': {
      const startedAt = Date.parse(prediction.created_at);
      const age = Number.isNaN(startedAt) ? 0 : now - startedAt;
      return age > PENDING_ABANDONED_AFTER_MS
        ? { kind: 'stalled', prediction, startedAt }
        : { kind: 'running', prediction, startedAt };
    }
    case 'FAILED':
      return { kind: 'failed', prediction, error: prediction.error };
    case 'COMPLETED': {
      // `result` is present exactly when the status is COMPLETED. A COMPLETED row
      // without one would be a contract violation; showing the turn as
      // un-analysed is honest, where inventing an empty result would not be.
      if (!prediction.result) return { kind: 'unanalysed' };
      return {
        kind: 'ready',
        prediction,
        result: prediction.result,
        drift: modelDrift(prediction.models, active),
        textEdited: textEditedSince(message, prediction),
      };
    }
  }
}

/** The risk colouring a timeline row takes, or `null` when there is no finding. */
export function turnRisk(analysis: TurnAnalysis): RiskLevel | null {
  return analysis.kind === 'ready' ? analysis.result.risk_level : null;
}

/** Whether the analysis can be shown but should carry a caution. */
export function needsAttention(analysis: TurnAnalysis): boolean {
  return analysis.kind === 'ready' && (analysis.drift.length > 0 || analysis.textEdited);
}

/**
 * Whether anything in the transcript is still being worked on, so the workspace
 * knows whether to keep polling. A stalled row does not count: nothing is
 * running, and polling for it would never end.
 */
export function hasRunningAnalysis(messages: readonly TranscriptMessage[], now: number): boolean {
  return messages.some(
    (message) =>
      isAnalysable(message.speaker) &&
      message.analysis?.status === 'PENDING' &&
      turnAnalysis(message, undefined, now).kind === 'running',
  );
}

/** What the toolbar says about the turns that are loaded. */
export interface TurnSummary {
  /** Subject turns — the only ones that can be analysed. */
  readonly analysable: number;
  /** Subject turns with a result. */
  readonly analysed: number;
  /** Analysed turns whose result is stale or predates an edit. */
  readonly needAttention: number;
  readonly running: number;
  readonly failed: number;
  /** Analysable turns with no result and nothing running. */
  readonly awaiting: number;
  /**
   * Analysed turns per level. High counts only ratings at or above the reader's
   * threshold, as the analytics do (ADR-056), so the toolbar and the figures
   * page never disagree; the rest are `uncertainHigh`.
   */
  readonly risk: Readonly<Record<RiskLevel, number>>;
  /** High ratings below the threshold: shown as uncertain and not counted as high. */
  readonly uncertainHigh: number;
}

export function summariseTurns(
  messages: readonly TranscriptMessage[],
  active: ActiveModels | undefined,
  now: number,
  riskThreshold = 0,
): TurnSummary {
  const risk: Record<RiskLevel, number> = { High: 0, Medium: 0, Low: 0 };
  let uncertainHigh = 0;
  let analysable = 0;
  let analysed = 0;
  let needAttentionCount = 0;
  let running = 0;
  let failed = 0;
  let awaiting = 0;

  for (const message of messages) {
    const state = turnAnalysis(message, active, now);
    if (state.kind === 'not_analysable') continue;
    analysable += 1;

    switch (state.kind) {
      case 'ready':
        analysed += 1;
        if (state.result.risk_level === 'High' && state.result.risk_confidence < riskThreshold) {
          uncertainHigh += 1;
        } else {
          risk[state.result.risk_level] += 1;
        }
        if (needsAttention(state)) needAttentionCount += 1;
        // A stale result is still a result, but the turn is owed a new one.
        if (state.drift.length > 0) awaiting += 1;
        break;
      case 'running':
        running += 1;
        break;
      case 'failed':
        failed += 1;
        awaiting += 1;
        break;
      case 'unanalysed':
      case 'stalled':
        awaiting += 1;
        break;
    }
  }

  return {
    analysable,
    analysed,
    needAttention: needAttentionCount,
    running,
    failed,
    awaiting,
    risk,
    uncertainHigh,
  };
}
