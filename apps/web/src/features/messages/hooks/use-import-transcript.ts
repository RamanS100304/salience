'use client';

import { useQueryClient } from '@tanstack/react-query';
import { useRouter } from 'next/navigation';
import * as React from 'react';

import { ApiError } from '@/lib/api/problem';
import { queryKeys } from '@/lib/query/keys';
import type { MessageCreate } from '@/types/api';

import { importMessages } from '../api';
import { MAX_BULK_MESSAGES, chunkMessages } from '../chunk';

/**
 * Import a whole transcript, in requests the API will accept.
 *
 * ## Sequential, never parallel
 *
 * `sequence_no` is allocated in the order the turns are given, so the chunks
 * must be sent one at a time and in order. Sending them concurrently would
 * interleave two chunks inside one conversation and shuffle the transcript in a
 * way nothing downstream could detect, let alone undo.
 *
 * ## Why a failure is reported rather than retried
 *
 * Each chunk is atomic on the server — all of it or none of it. The *sequence*
 * of chunks is not, and cannot be made so from here: `POST …/messages:bulk`
 * accepts no `Idempotency-Key`, unlike the single-message append (ADR-027). So
 * a chunk whose response is lost in transit may or may not have committed, and
 * retrying it would duplicate a section of a research transcript — a silent
 * corruption rather than a visible failure.
 *
 * The honest behaviour, and the one implemented here, is to stop at the first
 * failure and report exactly how many turns landed, so the person can look at
 * the transcript and decide. It is deliberately not hidden behind an automatic
 * retry.
 *
 * A key on the bulk endpoint would close this properly. That is a backend
 * change and belongs to a backend module; it is recorded in the M3b module
 * record rather than smuggled into a frontend delivery.
 */

export interface ImportProgress {
  /** Turns confirmed written so far. */
  created: number;
  total: number;
  chunk: number;
  chunks: number;
}

export type ImportState =
  | { phase: 'idle' }
  | { phase: 'running'; progress: ImportProgress }
  | { phase: 'done'; created: number; total: number }
  | { phase: 'failed'; created: number; total: number; message: string; partial: boolean };

export function useImportTranscript(sessionId: string) {
  const client = useQueryClient();
  const router = useRouter();
  const [state, setState] = React.useState<ImportState>({ phase: 'idle' });

  const reset = React.useCallback(() => setState({ phase: 'idle' }), []);

  const run = React.useCallback(
    async (messages: MessageCreate[]): Promise<boolean> => {
      const chunks = chunkMessages(messages, MAX_BULK_MESSAGES);
      const total = messages.length;
      let created = 0;

      setState({
        phase: 'running',
        progress: { created: 0, total, chunk: 0, chunks: chunks.length },
      });

      for (const [index, chunk] of chunks.entries()) {
        try {
          const result = await importMessages(sessionId, chunk);
          created += result.created;
          setState({
            phase: 'running',
            progress: { created, total, chunk: index + 1, chunks: chunks.length },
          });
        } catch (error) {
          const message =
            error instanceof ApiError
              ? error.code === 'SESSION_CLOSED'
                ? 'This conversation is closed and refuses new messages. Reopen it and try again.'
                : error.detailOrMessage
              : 'The import could not be completed.';

          // Whatever landed before the failure is real and is now in the
          // transcript, so the view has to be refreshed even on the sad path.
          if (created > 0) {
            void client.invalidateQueries({ queryKey: queryKeys.transcript.forSession(sessionId) });
            router.refresh();
          }

          setState({ phase: 'failed', created, total, message, partial: created > 0 });
          return false;
        }
      }

      void client.invalidateQueries({ queryKey: queryKeys.transcript.forSession(sessionId) });
      router.refresh();
      setState({ phase: 'done', created, total });
      return true;
    },
    [client, router, sessionId],
  );

  return { state, run, reset };
}
