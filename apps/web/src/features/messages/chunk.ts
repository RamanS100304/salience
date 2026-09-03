import type { MessageCreate } from '@/types/api';

/**
 * The API's own cap on one import (`MAX_BULK_MESSAGES` in
 * `apps/api/app/schemas/message.py`).
 *
 * The cap exists so that a single request cannot hold a conversation's row lock
 * — and therefore block every other append to it — for an unbounded time. The
 * client's job is to respect it rather than discover it as a 422.
 */
export const MAX_BULK_MESSAGES = 500;

/**
 * Split a transcript into requests the API will accept.
 *
 * Order is preserved across chunks and within them, which is the whole
 * contract: `sequence_no` is allocated in the order given, so the chunks must
 * be sent in order and one at a time. Sending them in parallel would interleave
 * two chunks' turns inside one conversation, and the transcript would be
 * shuffled in a way no later step could detect, let alone undo.
 */
export function chunkMessages(
  messages: readonly MessageCreate[],
  size: number = MAX_BULK_MESSAGES,
): MessageCreate[][] {
  const limit = Math.max(1, Math.min(Math.floor(size), MAX_BULK_MESSAGES));
  const chunks: MessageCreate[][] = [];

  for (let index = 0; index < messages.length; index += limit) {
    chunks.push(messages.slice(index, index + limit));
  }
  return chunks;
}
