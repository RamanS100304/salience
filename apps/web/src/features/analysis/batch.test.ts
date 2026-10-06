import { describe, expect, it, vi } from 'vitest';

import { ApiError } from '@/lib/api/problem';
import type {
  MessageAnalysisOutcome,
  SessionAnalysisProgress,
  SessionAnalysisResult,
} from '@/types/api';

import { analyseConversation, batchFraction, isTransient } from './batch';

const SESSION = '00000000-0000-7000-8000-000000000001';

function progress(overrides: Partial<SessionAnalysisProgress> = {}): SessionAnalysisProgress {
  return {
    subject_messages: 10,
    up_to_date: 0,
    in_progress: 0,
    awaiting: 10,
    other_speakers: 0,
    ...overrides,
  };
}

function outcome(sequence: number, status: 'COMPLETED' | 'FAILED'): MessageAnalysisOutcome {
  return {
    message_id: `m-${sequence}`,
    sequence_no: sequence,
    prediction_id: `p-${sequence}-${status}`,
    status,
    error_code: status === 'FAILED' ? 'AI_PROVIDER_ERROR' : null,
  };
}

function result(
  outcomes: MessageAnalysisOutcome[],
  state: Partial<SessionAnalysisProgress>,
): SessionAnalysisResult {
  const completed = outcomes.filter((entry) => entry.status === 'COMPLETED').length;
  return {
    session_id: SESSION,
    attempted: outcomes.length,
    completed,
    failed: outcomes.length - completed,
    outcomes,
    progress: progress(state),
  };
}

const noSleep = () => Promise.resolve();

function runner(...steps: (SessionAnalysisResult | Error)[]) {
  const queue = [...steps];
  return vi.fn(async () => {
    const next = queue.shift();
    if (!next) throw new Error('runner called more often than the test expected');
    if (next instanceof Error) throw next;
    return next;
  });
}

describe('analyseConversation', () => {
  it('keeps asking until nothing is awaiting', async () => {
    const run = runner(
      result([outcome(1, 'COMPLETED'), outcome(2, 'COMPLETED')], { up_to_date: 2, awaiting: 8 }),
      result([outcome(3, 'COMPLETED')], { up_to_date: 3, awaiting: 7 }),
      result([outcome(4, 'COMPLETED')], { up_to_date: 10, awaiting: 0 }),
    );
    const onBatch = vi.fn();

    const summary = await analyseConversation({
      run,
      signal: new AbortController().signal,
      onBatch,
      sleep: noSleep,
    });

    expect(summary.reason).toBe('done');
    expect(summary.batches).toBe(3);
    expect(summary.completed).toBe(4);
    expect(summary.failed).toEqual([]);
    expect(onBatch).toHaveBeenCalledTimes(3);
    expect(onBatch).toHaveBeenLastCalledWith(expect.objectContaining({ attempted: 1 }), 3);
  });

  it('finishes in one call when the first answer says nothing is awaiting', async () => {
    const run = runner(result([], { up_to_date: 10, awaiting: 0 }));
    const summary = await analyseConversation({
      run,
      signal: new AbortController().signal,
      sleep: noSleep,
    });
    expect(summary.reason).toBe('done');
    expect(run).toHaveBeenCalledTimes(1);
  });

  it('stops, rather than looping, when a batch completes nothing', async () => {
    const run = runner(
      result([outcome(1, 'COMPLETED')], { up_to_date: 1, awaiting: 9 }),
      result([outcome(2, 'FAILED'), outcome(3, 'FAILED')], { up_to_date: 1, awaiting: 9 }),
    );

    const summary = await analyseConversation({
      run,
      signal: new AbortController().signal,
      sleep: noSleep,
    });

    expect(summary.reason).toBe('stalled');
    expect(run).toHaveBeenCalledTimes(2);
    expect(summary.failed.map((entry) => entry.sequence_no)).toEqual([2, 3]);
  });

  it('forgets a failure that a later batch fixed', async () => {
    const run = runner(
      result([outcome(1, 'FAILED'), outcome(2, 'COMPLETED')], { up_to_date: 1, awaiting: 9 }),
      result([outcome(1, 'COMPLETED')], { up_to_date: 10, awaiting: 0 }),
    );

    const summary = await analyseConversation({
      run,
      signal: new AbortController().signal,
      sleep: noSleep,
    });

    expect(summary.reason).toBe('done');
    expect(summary.failed).toEqual([]);
    expect(summary.completed).toBe(2);
  });

  it('reports contention when a batch ran nothing but turns remain', async () => {
    const run = runner(result([], { in_progress: 3, awaiting: 7 }));
    const summary = await analyseConversation({
      run,
      signal: new AbortController().signal,
      sleep: noSleep,
    });
    expect(summary.reason).toBe('contended');
    expect(run).toHaveBeenCalledTimes(1);
  });

  it('stops at once when cancelled, without another request', async () => {
    const controller = new AbortController();
    const run = runner(
      result([outcome(1, 'COMPLETED')], { up_to_date: 1, awaiting: 9 }),
      result([outcome(2, 'COMPLETED')], { up_to_date: 2, awaiting: 8 }),
    );

    const summary = await analyseConversation({
      run,
      signal: controller.signal,
      sleep: noSleep,
      onBatch: () => controller.abort(),
    });

    expect(summary.reason).toBe('aborted');
    expect(run).toHaveBeenCalledTimes(1);
    expect(summary.completed).toBe(1);
  });

  it('retries a transient request failure and carries on', async () => {
    const run = runner(
      new ApiError('down', { status: 503, code: 'AI_PROVIDER_UNAVAILABLE' }),
      result([outcome(1, 'COMPLETED')], { up_to_date: 10, awaiting: 0 }),
    );
    const sleep = vi.fn(noSleep);

    const summary = await analyseConversation({ run, signal: new AbortController().signal, sleep });

    expect(summary.reason).toBe('done');
    expect(sleep).toHaveBeenCalledTimes(1);
  });

  it('gives up after the retries and hands back the error and what was done', async () => {
    const failure = new ApiError('nope', { status: 504, code: 'API_TIMEOUT' });
    const run = runner(
      result([outcome(1, 'COMPLETED')], { up_to_date: 1, awaiting: 9 }),
      failure,
      failure,
      failure,
    );

    const summary = await analyseConversation({
      run,
      signal: new AbortController().signal,
      sleep: noSleep,
      retries: 2,
    });

    expect(summary.reason).toBe('error');
    expect(summary.error).toBe(failure);
    expect(summary.completed).toBe(1);
    expect(summary.progress?.up_to_date).toBe(1);
  });

  it('does not retry an error a repeat cannot fix', async () => {
    const forbidden = new ApiError('no', { status: 403, code: 'PERMISSION_DENIED' });
    const run = runner(forbidden);
    const summary = await analyseConversation({
      run,
      signal: new AbortController().signal,
      sleep: noSleep,
    });
    expect(summary.reason).toBe('error');
    expect(run).toHaveBeenCalledTimes(1);
  });

  it('stops at its own ceiling if the server never says done', async () => {
    const run = vi.fn(async () =>
      result([outcome(1, 'COMPLETED')], { up_to_date: 1, awaiting: 9 }),
    );
    const summary = await analyseConversation({
      run,
      signal: new AbortController().signal,
      sleep: noSleep,
      maxBatches: 5,
    });
    expect(summary.reason).toBe('limit');
    expect(run).toHaveBeenCalledTimes(5);
  });
});

describe('isTransient', () => {
  it('treats server errors, rate limits and client timeouts as worth repeating', () => {
    expect(isTransient(new ApiError('x', { status: 503 }))).toBe(true);
    expect(isTransient(new ApiError('x', { status: 429 }))).toBe(true);
    expect(isTransient(new ApiError('x', { status: 0, code: 'API_TIMEOUT' }))).toBe(true);
  });

  it('does not repeat a refusal, or something that is not an ApiError', () => {
    expect(isTransient(new ApiError('x', { status: 403 }))).toBe(false);
    expect(isTransient(new ApiError('x', { status: 409 }))).toBe(false);
    expect(isTransient(new Error('boom'))).toBe(false);
  });
});

describe('batchFraction', () => {
  it('is the share of subject turns the current models have analysed', () => {
    expect(batchFraction(progress({ subject_messages: 8, up_to_date: 2, awaiting: 6 }))).toBe(0.25);
  });

  it('is null when there is nothing to analyse', () => {
    expect(batchFraction(progress({ subject_messages: 0, up_to_date: 0, awaiting: 0 }))).toBeNull();
  });
});
