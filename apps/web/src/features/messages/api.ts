import { clientFetch, clientRequest } from '@/lib/api/client';
import { endpoints } from '@/lib/api/endpoints';
import type {
  Message,
  MessageBulkResult,
  MessageCreate,
  MessageUpdate,
  TranscriptPage,
} from '@/types/api';

/**
 * Browser-side transcript calls.
 *
 * The transcript is the one surface in M3 that owns a client cache rather than
 * re-rendering from the server (see `lib/api/client.ts` for why), so it is also
 * the one that needs typed fetchers of its own.
 */

export const TRANSCRIPT_PAGE_SIZE = 50;

/** How many turns a slice may carry. Matches the API's own ceiling. */
export const MAX_TRANSCRIPT_LIMIT = 200;

export interface TranscriptSliceParams {
  cursor?: string | null;
  limit?: number;
  signal?: AbortSignal;
}

export async function fetchTranscriptSlice(
  sessionId: string,
  { cursor, limit = TRANSCRIPT_PAGE_SIZE, signal }: TranscriptSliceParams = {},
): Promise<TranscriptPage> {
  const query = new URLSearchParams({
    limit: String(Math.min(limit, MAX_TRANSCRIPT_LIMIT)),
  });
  if (cursor) query.set('cursor', cursor);

  return clientFetch<TranscriptPage>(
    `${endpoints.conversationSessions.transcript(sessionId)}?${query.toString()}`,
    { signal },
  );
}

export interface AppendResult {
  message: Message;
  /**
   * True when the API answered 200 rather than 201 — the idempotency key had
   * been used before and **nothing was created** (ADR-027). An optimistic list
   * must not add a second row in that case; it already has this turn.
   */
  replayed: boolean;
}

export async function appendMessage(
  sessionId: string,
  input: MessageCreate,
  idempotencyKey: string,
): Promise<AppendResult> {
  const response = await clientRequest<Message>(
    endpoints.conversationSessions.appendMessage(sessionId),
    { method: 'POST', json: input, idempotencyKey },
  );

  return { message: response.data, replayed: response.status === 200 };
}

export async function updateMessage(messageId: string, patch: MessageUpdate): Promise<Message> {
  return clientFetch<Message>(endpoints.messages.detail(messageId), {
    method: 'PATCH',
    json: patch,
  });
}

export async function deleteMessage(messageId: string): Promise<void> {
  await clientFetch<void>(endpoints.messages.detail(messageId), { method: 'DELETE' });
}

/**
 * One chunk of an import.
 *
 * Note what is *not* here: an idempotency key. `POST …/messages:bulk` does not
 * accept one — only the single-message append does — so a chunk whose response
 * is lost cannot be safely retried, because the write may have committed. The
 * importer therefore never retries a chunk on its own; it stops, reports
 * exactly how many turns landed, and leaves the decision to the person. See
 * `use-import-transcript.ts`.
 */
export async function importMessages(
  sessionId: string,
  messages: MessageCreate[],
): Promise<MessageBulkResult> {
  return clientFetch<MessageBulkResult>(endpoints.conversationSessions.importMessages(sessionId), {
    method: 'POST',
    json: { messages },
  });
}

// ------------------------------------------------------------- optimistic --

/**
 * The prefix that marks a turn the browser invented and the API has not
 * confirmed.
 *
 * A sentinel id rather than a parallel `pending` flag on the cached row: the
 * cache holds `Message` values, the API's ids are UUIDs, and `optimistic:` can
 * never collide with one. It also means every consumer answers "is this real?"
 * the same way, instead of some checking a flag that others forget to set.
 */
const OPTIMISTIC_PREFIX = 'optimistic:';

export function optimisticId(key: string): string {
  return `${OPTIMISTIC_PREFIX}${key}`;
}

export function isOptimistic(message: Pick<Message, 'id'>): boolean {
  return message.id.startsWith(OPTIMISTIC_PREFIX);
}
