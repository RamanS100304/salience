import { type TranscriptData, patchMessage } from '@/features/messages/cache';
import type { MessageTags, Prediction } from '@/types/api';

/**
 * Patching what a mutation returned into the transcript cache.
 *
 * ADR-031 made the transcript the one client cache for a conversation's turns,
 * and a turn's analysis, tags and note count ride along on each item. So when an
 * analysis finishes or a tag set changes, the answer is not a second cache and
 * not a refetch — it is these functions: take the cache, replace one field of
 * one item, give the cache back.
 *
 * They are pure on purpose, with the same contract as `features/messages/cache.ts`
 * (which supplies the lookup): data in, data out, the same object back when
 * nothing changed.
 */

/**
 * Put a prediction on its turn.
 *
 * Never replaces a newer attempt with an older one. Responses to overlapping
 * requests can arrive in either order — a slow first analysis finishing after a
 * quick re-analysis — and the transcript must end up showing the latest attempt,
 * not the last to arrive. Equal timestamps take the incoming one, which is how a
 * `PENDING` row gives way to its own `COMPLETED` row (same id, same start).
 */
export function withAnalysis(
  data: TranscriptData | undefined,
  prediction: Prediction,
): TranscriptData | undefined {
  return patchMessage(data, prediction.message_id, (message) => {
    const current = message.analysis;
    if (current && current.id !== prediction.id) {
      if (Date.parse(current.created_at) > Date.parse(prediction.created_at)) return message;
    }
    return { ...message, analysis: prediction };
  });
}

/** Replace the full set of tags shown on a turn (`PUT` returns everyone's). */
export function withTags(
  data: TranscriptData | undefined,
  update: MessageTags,
): TranscriptData | undefined {
  return patchMessage(data, update.message_id, (message) => ({ ...message, tags: update.tags }));
}

/** Set a turn's note count to what a freshly fetched thread says it is. */
export function withNoteCount(
  data: TranscriptData | undefined,
  messageId: string,
  count: number,
): TranscriptData | undefined {
  return patchMessage(data, messageId, (message) =>
    (message.note_count ?? 0) === count ? message : { ...message, note_count: count },
  );
}
