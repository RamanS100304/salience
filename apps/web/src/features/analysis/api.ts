import { clientFetch, clientRequest } from '@/lib/api/client';
import { endpoints } from '@/lib/api/endpoints';
import type {
  ActiveModels,
  MessageTags,
  Prediction,
  PredictionPage,
  ReviewerNote,
  ReviewerNotePage,
  ReviewerNoteRevisionPage,
  SessionAnalysisResult,
  Tag,
  TagColor,
  TagPage,
} from '@/types/api';

/**
 * Browser-side calls for the analysis workspace.
 *
 * Same rules as `features/messages/api.ts`: everything goes through the BFF
 * proxy, and nothing here knows about the cache. Hooks own what happens to a
 * response; these only say how to ask.
 */

export const NOTES_PAGE_SIZE = 50;
export const REVISIONS_PAGE_SIZE = 50;
export const HISTORY_PAGE_SIZE = 10;
export const TAG_PAGE_SIZE = 50;

function pageQuery(page: number, pageSize: number, extra: Record<string, string> = {}): string {
  return new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
    ...extra,
  }).toString();
}

// ----------------------------------------------------------------- models --

export function fetchActiveModels(signal?: AbortSignal): Promise<ActiveModels> {
  return clientFetch<ActiveModels>(endpoints.models.active(), { signal });
}

// --------------------------------------------------------------- analysis --

export interface AnalyseMessageResult {
  readonly prediction: Prediction;
  /** True on 201: the models ran. False on 200: they had already analysed this turn. */
  readonly ran: boolean;
}

/**
 * Analyse one turn.
 *
 * Takes no body and no idempotency key, and needs neither: asking twice is safe
 * by construction. A turn the current models have already analysed answers 200
 * with the existing result and runs nothing; one being analysed right now
 * answers 409 `ANALYSIS_IN_PROGRESS`.
 *
 * The timeout is longer than a read's. An analysis runs inside the request and
 * takes about two seconds against a remote database; the default already allows
 * for that, but this one is stated so the next person to shorten the default
 * sees what depends on it.
 */
export async function analyseMessage(
  messageId: string,
  signal?: AbortSignal,
): Promise<AnalyseMessageResult> {
  const response = await clientRequest<Prediction>(endpoints.messages.analyze(messageId), {
    method: 'POST',
    signal,
  });
  return { prediction: response.data, ran: response.status === 201 };
}

/** One bounded batch. No `limit`: the server's default and time budget decide (see `batch.ts`). */
export function analyseSession(
  sessionId: string,
  signal?: AbortSignal,
): Promise<SessionAnalysisResult> {
  return clientFetch<SessionAnalysisResult>(endpoints.conversationSessions.analyze(sessionId), {
    method: 'POST',
    signal,
  });
}

/** Newest first. `pageSize` of 1 is "the latest attempt", which is how a turn's row is refreshed. */
export function fetchPredictionHistory(
  messageId: string,
  page: number,
  signal?: AbortSignal,
  pageSize: number = HISTORY_PAGE_SIZE,
): Promise<PredictionPage> {
  return clientFetch<PredictionPage>(
    `${endpoints.messages.predictions(messageId)}?${pageQuery(page, pageSize)}`,
    { signal },
  );
}

// ------------------------------------------------------------------ notes --

export function fetchNotes(
  messageId: string,
  page: number,
  signal?: AbortSignal,
): Promise<ReviewerNotePage> {
  return clientFetch<ReviewerNotePage>(
    `${endpoints.messages.notes(messageId)}?${pageQuery(page, NOTES_PAGE_SIZE)}`,
    { signal },
  );
}

export function createNote(messageId: string, body: string): Promise<ReviewerNote> {
  return clientFetch<ReviewerNote>(endpoints.messages.notes(messageId), {
    method: 'POST',
    json: { body },
  });
}

export function updateNote(
  noteId: string,
  input: { body: string; revision: number },
): Promise<ReviewerNote> {
  return clientFetch<ReviewerNote>(endpoints.notes.detail(noteId), {
    method: 'PATCH',
    json: input,
  });
}

export async function deleteNote(noteId: string): Promise<void> {
  await clientFetch<void>(endpoints.notes.detail(noteId), { method: 'DELETE' });
}

export function fetchNoteRevisions(
  noteId: string,
  page: number,
  signal?: AbortSignal,
): Promise<ReviewerNoteRevisionPage> {
  return clientFetch<ReviewerNoteRevisionPage>(
    `${endpoints.notes.revisions(noteId)}?${pageQuery(page, REVISIONS_PAGE_SIZE)}`,
    { signal },
  );
}

// ------------------------------------------------------------------- tags --

/** The caller's own vocabulary, optionally narrowed by part of a name. */
export function fetchTags(search: string, signal?: AbortSignal): Promise<TagPage> {
  const trimmed = search.trim();
  return clientFetch<TagPage>(
    `${endpoints.tags.list()}?${pageQuery(1, TAG_PAGE_SIZE, trimmed ? { q: trimmed } : {})}`,
    { signal },
  );
}

export function createTag(input: { name: string; color: TagColor }): Promise<Tag> {
  return clientFetch<Tag>(endpoints.tags.create(), { method: 'POST', json: input });
}

/** Replace the caller's own tags on a turn. Returns everyone's, after the change. */
export function replaceMessageTags(
  messageId: string,
  tagIds: readonly string[],
): Promise<MessageTags> {
  return clientFetch<MessageTags>(endpoints.messages.tags(messageId), {
    method: 'PUT',
    json: { tag_ids: tagIds },
  });
}
