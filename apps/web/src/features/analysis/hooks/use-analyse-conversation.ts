'use client';

import * as React from 'react';

import { ApiError } from '@/lib/api/problem';
import { notify } from '@/lib/toast';
import type { MessageAnalysisOutcome, SessionAnalysisProgress } from '@/types/api';

import { analyseSession } from '../api';
import { type BatchRunSummary, analyseConversation } from '../batch';
import { useAnalysisCache } from './use-analysis-cache';

/**
 * Analyse a whole conversation, and say how it is going.
 *
 * The loop itself is `batch.ts`; this hook is the part that belongs to React:
 * state for the toolbar, an `AbortController` that is cancelled when the person
 * presses Stop or leaves the page, and the step that turns each batch's outcomes
 * into rows on the screen.
 *
 * ## From outcomes to rows
 *
 * A batch answers with ids and statuses, not predictions. For each outcome the
 * hook fetches that turn's latest prediction and patches it into the transcript
 * cache — one small request per turn the batch touched, in parallel, rather than
 * re-reading every loaded page. The next batch does not start until those are in,
 * so the timeline fills in at the pace the work happens. If any patch fails the
 * transcript is re-read once at the end, so a flaky moment cannot leave a row
 * showing less than the server knows.
 */

export type ConversationRun =
  | { readonly phase: 'idle' }
  | {
      readonly phase: 'running';
      readonly startedAt: number;
      readonly batches: number;
      readonly completed: number;
      readonly progress: SessionAnalysisProgress | null;
    }
  | { readonly phase: 'finished'; readonly summary: BatchRunSummary; readonly finishedAt: number };

export interface ConversationRunControls {
  readonly run: ConversationRun;
  start: () => void;
  stop: () => void;
  dismiss: () => void;
}

export function useAnalyseConversation(sessionId: string): ConversationRunControls {
  const { refreshLatest, refetchTranscript } = useAnalysisCache(sessionId);

  const [run, setRun] = React.useState<ConversationRun>({ phase: 'idle' });
  const controller = React.useRef<AbortController | null>(null);

  // Leaving the page ends the run. The server finishes whatever turn it is on
  // and nothing is lost: every call is safe to repeat, and the next visit picks
  // up where this one stopped.
  React.useEffect(() => () => controller.current?.abort(), []);

  const syncOutcomes = React.useCallback(
    async (outcomes: readonly MessageAnalysisOutcome[], signal: AbortSignal) => {
      const results = await Promise.allSettled(
        outcomes.map((outcome) => refreshLatest(outcome.message_id, signal)),
      );
      return results.every((result) => result.status === 'fulfilled');
    },
    [refreshLatest],
  );

  const start = React.useCallback(() => {
    if (controller.current) return;

    const abort = new AbortController();
    controller.current = abort;
    const startedAt = Date.now();
    let patchedEverything = true;

    setRun({ phase: 'running', startedAt, batches: 0, completed: 0, progress: null });

    void analyseConversation({
      run: (signal) => analyseSession(sessionId, signal),
      signal: abort.signal,
      async onBatch(result, batches) {
        setRun((current) =>
          current.phase === 'running'
            ? {
                ...current,
                batches,
                completed: current.completed + result.completed,
                progress: result.progress,
              }
            : current,
        );
        const ok = await syncOutcomes(result.outcomes, abort.signal);
        if (!ok) patchedEverything = false;
      },
    })
      .then(async (summary) => {
        // A run that ends on a cancelled or failed request cannot know what that
        // request did. Stopping aborts the browser's wait, not the server's work,
        // so the batch in flight may well have finished. Reading the transcript
        // once is what makes the counts true again.
        const outcomeUnknown = summary.reason === 'aborted' || summary.reason === 'error';
        if (!patchedEverything || outcomeUnknown) await refetchTranscript();
        setRun({ phase: 'finished', summary, finishedAt: Date.now() });
        announce(summary);
      })
      .finally(() => {
        controller.current = null;
      });
  }, [sessionId, syncOutcomes, refetchTranscript]);

  const stop = React.useCallback(() => controller.current?.abort(), []);
  const dismiss = React.useCallback(() => setRun({ phase: 'idle' }), []);

  return { run, start, stop, dismiss };
}

function announce(summary: BatchRunSummary): void {
  const count = (n: number) => `${n} ${n === 1 ? 'message' : 'messages'}`;

  switch (summary.reason) {
    case 'done':
      if (summary.failed.length > 0) {
        notify.error(
          `Analysed ${count(summary.completed)}; ${summary.failed.length} failed`,
          'The failed messages are marked in the transcript. Run the conversation again to retry them.',
        );
      } else if (summary.completed === 0) {
        notify.info('Already up to date', 'Every message has been analysed by the current models.');
      } else {
        notify.success(`Analysed ${count(summary.completed)}`);
      }
      return;
    case 'stalled':
      notify.error(
        'The analysis stopped',
        `${count(summary.failed.length)} failed and no further message could be completed. Try again once the model is available.`,
      );
      return;
    case 'contended':
      notify.info(
        'Another analysis is running',
        'Every remaining message is already being analysed. They will appear as they finish.',
      );
      return;
    case 'aborted':
      notify.info(
        'Stopped',
        `${count(summary.completed)} analysed before stopping. Run it again to continue.`,
      );
      return;
    case 'error':
      notify.error(
        'The analysis could not continue',
        summary.error instanceof ApiError
          ? `${summary.error.detailOrMessage} ${count(summary.completed)} were analysed first; run it again to continue.`
          : 'Run it again to continue where it stopped.',
      );
      return;
    case 'limit':
      notify.error(
        'The analysis stopped early',
        'It reached its safety limit. Run it again to continue.',
      );
      return;
  }
}
