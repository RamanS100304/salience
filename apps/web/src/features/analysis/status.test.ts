import { describe, expect, it } from 'vitest';

import {
  PENDING_ABANDONED_AFTER_MS,
  hasRunningAnalysis,
  needsAttention,
  summariseTurns,
  turnAnalysis,
  turnRisk,
} from './status';
import {
  T0,
  T1,
  T2,
  activeModels,
  analysisResult,
  message,
  modelVersion,
  prediction,
  predictionModels,
} from './test-support';

const NOW = Date.parse(T2);

describe('turnAnalysis', () => {
  it('does not analyse the other speakers', () => {
    expect(turnAnalysis(message({ speaker: 'COUNSELOR' }), undefined, NOW)).toEqual({
      kind: 'not_analysable',
      speaker: 'COUNSELOR',
    });
    expect(turnAnalysis(message({ speaker: 'SYSTEM' }), undefined, NOW).kind).toBe(
      'not_analysable',
    );
  });

  it('says unanalysed when a subject turn has no prediction', () => {
    expect(turnAnalysis(message(), undefined, NOW)).toEqual({ kind: 'unanalysed' });
  });

  it('exposes the result of a completed analysis', () => {
    const state = turnAnalysis(message({ analysis: prediction() }), activeModels(), NOW);
    expect(state.kind).toBe('ready');
    if (state.kind !== 'ready') return;
    expect(state.result.risk_level).toBe('High');
    expect(state.drift).toEqual([]);
    expect(state.textEdited).toBe(false);
  });

  it('treats a recent PENDING row as running', () => {
    const pending = prediction({
      status: 'PENDING',
      result: null,
      completed_at: null,
      created_at: T2,
    });
    expect(turnAnalysis(message({ analysis: pending }), undefined, NOW + 4_000).kind).toBe(
      'running',
    );
  });

  it('treats a PENDING row older than the server timeout as stalled', () => {
    const pending = prediction({
      status: 'PENDING',
      result: null,
      completed_at: null,
      created_at: T0,
    });
    const later = Date.parse(T0) + PENDING_ABANDONED_AFTER_MS + 1;
    expect(turnAnalysis(message({ analysis: pending }), undefined, later).kind).toBe('stalled');
  });

  it('carries the error of a failed attempt', () => {
    const failed = prediction({
      status: 'FAILED',
      result: null,
      error: { code: 'AI_PROVIDER_ERROR', message: 'upstream said no' },
    });
    const state = turnAnalysis(message({ analysis: failed }), undefined, NOW);
    expect(state).toMatchObject({ kind: 'failed', error: { code: 'AI_PROVIDER_ERROR' } });
  });

  it('shows a COMPLETED row with no result as unanalysed rather than inventing one', () => {
    const odd = prediction({ result: null });
    expect(turnAnalysis(message({ analysis: odd }), undefined, NOW)).toEqual({
      kind: 'unanalysed',
    });
  });

  it('lists the models that changed since the analysis', () => {
    const old = prediction({
      models: predictionModels({ distress: modelVersion('DISTRESS', { version: '0.9.0' }) }),
    });
    const state = turnAnalysis(message({ analysis: old }), activeModels(), NOW);
    expect(state.kind === 'ready' && state.drift.map((entry) => entry.slot)).toEqual(['distress']);
  });

  it('flags an edit made after the attempt began', () => {
    const edited = message({ analysis: prediction({ created_at: T1 }), updated_at: T2 });
    const state = turnAnalysis(edited, activeModels(), NOW);
    expect(state.kind === 'ready' && state.textEdited).toBe(true);
  });
});

describe('turnRisk and needsAttention', () => {
  it('colours only turns that have a finding', () => {
    expect(turnRisk(turnAnalysis(message(), undefined, NOW))).toBeNull();
    expect(turnRisk(turnAnalysis(message({ analysis: prediction() }), undefined, NOW))).toBe(
      'High',
    );
  });

  it('asks for attention on a stale or edited analysis, not on a current one', () => {
    const current = turnAnalysis(message({ analysis: prediction() }), activeModels(), NOW);
    const edited = turnAnalysis(
      message({ analysis: prediction({ created_at: T1 }), updated_at: T2 }),
      activeModels(),
      NOW,
    );
    expect(needsAttention(current)).toBe(false);
    expect(needsAttention(edited)).toBe(true);
  });
});

describe('hasRunningAnalysis', () => {
  const pending = prediction({
    status: 'PENDING',
    result: null,
    completed_at: null,
    created_at: T2,
  });

  it('is true while a recent PENDING row exists', () => {
    expect(hasRunningAnalysis([message({ analysis: pending })], NOW)).toBe(true);
  });

  it('is false once the row is old enough to be abandoned, so polling ends', () => {
    expect(
      hasRunningAnalysis([message({ analysis: pending })], NOW + PENDING_ABANDONED_AFTER_MS + 1),
    ).toBe(false);
  });

  it('is false when nothing is pending', () => {
    expect(hasRunningAnalysis([message({ analysis: prediction() }), message()], NOW)).toBe(false);
  });
});

describe('summariseTurns', () => {
  const pending = prediction({
    status: 'PENDING',
    result: null,
    completed_at: null,
    created_at: T2,
  });
  const failedAttempt = prediction({ status: 'FAILED', result: null });
  const stale = prediction({
    models: predictionModels({ distress: modelVersion('DISTRESS', { version: '0.9.0' }) }),
  });

  it('counts each kind of turn and the risk distribution of the analysed ones', () => {
    const summary = summariseTurns(
      [
        message({ id: 'a', analysis: prediction() }),
        message({
          id: 'b',
          analysis: prediction({ result: analysisResult({ risk_level: 'Low' }) }),
        }),
        message({ id: 'c' }),
        message({ id: 'd', analysis: pending }),
        message({ id: 'e', analysis: failedAttempt }),
        message({ id: 'f', speaker: 'COUNSELOR' }),
      ],
      activeModels(),
      NOW,
    );

    expect(summary).toMatchObject({
      analysable: 5,
      analysed: 2,
      running: 1,
      failed: 1,
      awaiting: 2,
      needAttention: 0,
      risk: { High: 1, Medium: 0, Low: 1 },
    });
  });

  it('keeps a stale result in the risk counts but owes the turn a new analysis', () => {
    const summary = summariseTurns([message({ analysis: stale })], activeModels(), NOW);
    expect(summary).toMatchObject({ analysed: 1, awaiting: 1, needAttention: 1 });
    expect(summary.risk.High).toBe(1);
  });

  it('counts a High rating below the reader’s threshold as uncertain, not as high', () => {
    const unsure = prediction({
      result: analysisResult({ risk_level: 'High', risk_confidence: 0.6 }),
    });
    const sure = prediction({
      result: analysisResult({ risk_level: 'High', risk_confidence: 0.9 }),
    });
    const summary = summariseTurns(
      [message({ id: 'a', analysis: unsure }), message({ id: 'b', analysis: sure })],
      activeModels(),
      NOW,
      0.7,
    );
    expect(summary.risk.High).toBe(1);
    expect(summary.uncertainHigh).toBe(1);
    expect(summary.analysed).toBe(2);
  });

  it('is all zeros for no turns', () => {
    expect(summariseTurns([], undefined, NOW)).toMatchObject({ analysable: 0, awaiting: 0 });
  });
});
