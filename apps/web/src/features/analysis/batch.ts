import { ApiError } from '@/lib/api/problem';
import type {
  MessageAnalysisOutcome,
  SessionAnalysisProgress,
  SessionAnalysisResult,
} from '@/types/api';

/**
 * Analysing a whole conversation: a loop over a bounded endpoint.
 *
 * `POST /sessions/{id}:analyze` does at most a handful of turns per call — it
 * has a time budget, because inference runs inside the request (ADR-043) — and
 * answers with `progress.awaiting`, how many turns the running models still owe
 * an analysis. The caller's job is to ask again until that is zero. This module
 * is that loop, with the fetch injected so every stopping rule can be tested
 * without a network.
 *
 * It sends **no `limit`**. The server's default and its time budget decide how
 * much one call does; a client that picked a number would be guessing at a
 * latency it cannot see (the database may be in the next room or in another
 * country), and would be the one thing to change when that moves.
 *
 * ## When it stops
 *
 * - `done` — nothing is awaiting. The only outcome that means "finished".
 * - `stalled` — a batch ran turns and **none completed**. The server counts a
 *   failed turn as still awaiting and retries it at the head of the next batch,
 *   so asking again would repeat the same failures for ever. Stopping and
 *   reporting them is the useful thing; the person can retry when the provider
 *   is back.
 * - `contended` — a batch ran nothing at all. Every candidate turn was already
 *   being analysed by someone else, so there is nothing for this loop to do yet.
 * - `aborted` — the caller cancelled (the person navigated away or pressed Stop).
 * - `error` — a request failed even after the retries below. The loop is
 *   resumable by construction (the server skips what is done), so the person
 *   can simply start it again.
 * - `limit` — a ceiling on batches, so a misbehaving server cannot make this
 *   spin. It should be unreachable.
 */

export type BatchStopReason = 'done' | 'stalled' | 'contended' | 'aborted' | 'error' | 'limit';

export interface BatchRunSummary {
  readonly reason: BatchStopReason;
  /** Calls made, including a final one that found nothing to do. */
  readonly batches: number;
  /** Turns analysed successfully across the whole run. */
  readonly completed: number;
  /**
   * Turns whose **latest** attempt in this run failed. A turn that failed in one
   * batch and succeeded in a later one is not in here.
   */
  readonly failed: readonly MessageAnalysisOutcome[];
  /** The server's last word on where the conversation stands. */
  readonly progress: SessionAnalysisProgress | null;
  /** Present when `reason` is `error`. */
  readonly error: unknown;
}

export interface BatchRunOptions {
  /** One call to `POST /sessions/{id}:analyze`, with no `limit`. */
  readonly run: (signal: AbortSignal) => Promise<SessionAnalysisResult>;
  readonly signal: AbortSignal;
  /**
   * Called after every batch, so the interface can patch the cache and move the
   * bar. Awaited: the loop does not start the next batch until the cache has
   * caught up with this one, so the rows change at the pace the work does.
   */
  readonly onBatch?: (result: SessionAnalysisResult, batchNumber: number) => void | Promise<void>;
  /** Extra attempts for a request that fails in a way worth retrying. */
  readonly retries?: number;
  /** Pause before a retry; injected so tests need not wait. */
  readonly sleep?: (milliseconds: number, signal: AbortSignal) => Promise<void>;
  /** Ceiling on calls. */
  readonly maxBatches?: number;
}

const DEFAULT_RETRIES = 2;
const RETRY_DELAY_MS = 600;
const DEFAULT_MAX_BATCHES = 1_000;

export function sleepWithSignal(milliseconds: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    if (signal.aborted) {
      resolve();
      return;
    }
    const finish = () => {
      clearTimeout(timer);
      signal.removeEventListener('abort', finish);
      resolve();
    };
    const timer = setTimeout(finish, milliseconds);
    signal.addEventListener('abort', finish, { once: true });
  });
}

/** Whether an error is the kind a repeat of the same request could get past. */
export function isTransient(error: unknown): boolean {
  if (error instanceof ApiError) {
    // 0 is the client's own "could not reach / timed out"; both are transient.
    // 502 `AI_PROVIDER_ERROR` never reaches here — it is a per-turn outcome in a
    // batch — but 503 `AI_PROVIDER_UNAVAILABLE` can, and is worth one more try.
    return error.isRetryable || error.status === 0;
  }
  return false;
}

export async function analyseConversation(options: BatchRunOptions): Promise<BatchRunSummary> {
  const {
    run,
    signal,
    onBatch,
    retries = DEFAULT_RETRIES,
    sleep = sleepWithSignal,
    maxBatches = DEFAULT_MAX_BATCHES,
  } = options;

  const latest = new Map<string, MessageAnalysisOutcome>();
  let batches = 0;
  let completed = 0;
  let progress: SessionAnalysisProgress | null = null;

  const summary = (reason: BatchStopReason, error: unknown = null): BatchRunSummary => ({
    reason,
    batches,
    completed,
    failed: [...latest.values()]
      .filter((outcome) => outcome.status === 'FAILED')
      .sort((a, b) => a.sequence_no - b.sequence_no),
    progress,
    error,
  });

  while (batches < maxBatches) {
    if (signal.aborted) return summary('aborted');

    let result: SessionAnalysisResult | null = null;
    let lastError: unknown = null;

    for (let attempt = 0; attempt <= retries; attempt += 1) {
      try {
        result = await run(signal);
        break;
      } catch (error) {
        if (signal.aborted) return summary('aborted');
        lastError = error;
        if (!isTransient(error) || attempt === retries) break;
        await sleep(RETRY_DELAY_MS * (attempt + 1), signal);
        if (signal.aborted) return summary('aborted');
      }
    }

    if (!result) return summary('error', lastError);

    batches += 1;
    completed += result.completed;
    progress = result.progress;
    for (const outcome of result.outcomes) latest.set(outcome.message_id, outcome);
    await onBatch?.(result, batches);

    if (result.progress.awaiting === 0) return summary('done');
    if (result.attempted === 0) return summary('contended');
    if (result.completed === 0) return summary('stalled');
  }

  return summary('limit');
}

/**
 * How far along a run is, 0–1, from the server's own counts.
 *
 * `up_to_date` over `subject_messages`: both are the *current models'* view, so
 * after a model change a conversation that was fully analysed starts again at 0,
 * which is the truth. `null` when there are no turns to analyse, so the caller
 * shows nothing rather than a bar stuck at 0 or a divide by zero.
 */
export function batchFraction(progress: SessionAnalysisProgress): number | null {
  if (progress.subject_messages === 0) return null;
  return Math.min(1, progress.up_to_date / progress.subject_messages);
}
