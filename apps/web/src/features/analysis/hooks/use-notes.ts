'use client';

import {
  type InfiniteData,
  useInfiniteQuery,
  useMutation,
  useQueryClient,
} from '@tanstack/react-query';
import * as React from 'react';

import type { TranscriptData } from '@/features/messages/cache';
import { ApiError } from '@/lib/api/problem';
import { queryKeys } from '@/lib/query/keys';
import { notify } from '@/lib/toast';
import type { ReviewerNotePage, ReviewerNoteRevisionPage } from '@/types/api';

import { createNote, deleteNote, fetchNoteRevisions, fetchNotes, updateNote } from '../api';
import { withNoteCount } from '../cache';
import {
  type NoteThread,
  appendToThread,
  removeFromThread,
  replaceInThread,
  threadNotes,
  threadTotal,
} from '../notes';

/**
 * A turn's reviewer notes.
 *
 * The thread is its own query, keyed by turn and fetched when the turn is
 * selected, because the transcript carries only a *count*. It is not a second
 * copy of anything the transcript has. What flows the other way is that count:
 * whenever the thread's own total changes — this tab adding a note, or a refetch
 * discovering someone else's — it is written into the transcript item, so the
 * timeline's "3 notes" is never older than the thread beside it.
 */
export function useNotes(sessionId: string, messageId: string) {
  const client = useQueryClient();

  const query = useInfiniteQuery<
    ReviewerNotePage,
    Error,
    NoteThread,
    ReturnType<typeof queryKeys.notes.thread>,
    number
  >({
    queryKey: queryKeys.notes.thread(messageId),
    initialPageParam: 1 as number,
    queryFn: ({ pageParam, signal }) => fetchNotes(messageId, pageParam, signal),
    getNextPageParam: (last) => (last.meta.has_next ? last.meta.page + 1 : undefined),
  });

  const notes = React.useMemo(() => threadNotes(query.data), [query.data]);
  const total = threadTotal(query.data);

  React.useEffect(() => {
    if (total === null) return;
    client.setQueryData<TranscriptData>(queryKeys.transcript.forSession(sessionId), (data) =>
      withNoteCount(data, messageId, total),
    );
  }, [client, sessionId, messageId, total]);

  return { ...query, notes, total };
}

export function useCreateNote(messageId: string) {
  const client = useQueryClient();
  const key = queryKeys.notes.thread(messageId);

  return useMutation({
    mutationFn: (body: string) => createNote(messageId, body),

    onSuccess(note) {
      const thread = client.getQueryData<NoteThread>(key);
      const hasUnloadedPages = thread?.pages.at(-1)?.meta.has_next ?? true;

      if (hasUnloadedPages) {
        // Notes are oldest-first, so a new one belongs after pages that are not
        // loaded. Appending it to the last loaded page would put it in the
        // middle; reading the thread again puts it where it is.
        void client.invalidateQueries({ queryKey: key });
      } else {
        client.setQueryData<NoteThread>(key, (data) => appendToThread(data, note));
      }
    },

    onError(error) {
      notify.error(
        'That note was not saved',
        error instanceof ApiError ? error.detailOrMessage : 'Try again.',
      );
    },
  });
}

export interface UpdateNoteVariables {
  noteId: string;
  body: string;
  /** The revision the editor last read — what makes a clash a 409 rather than a lost edit. */
  revision: number;
}

/**
 * Edit a note.
 *
 * A 409 `NOTE_REVISION_CONFLICT` means someone saved a newer version while this
 * one was open. The mutation fails — the caller reads `error.code` to explain it
 * and keeps the person's draft — and the thread is re-read so the newer version
 * and its revision number are on screen. Saving again is then an informed choice
 * against the current revision, which is the whole point of the check.
 */
export function useUpdateNote(messageId: string) {
  const client = useQueryClient();
  const key = queryKeys.notes.thread(messageId);

  return useMutation({
    mutationFn: ({ noteId, body, revision }: UpdateNoteVariables) =>
      updateNote(noteId, { body, revision }),

    onSuccess(note) {
      client.setQueryData<NoteThread>(key, (data) => replaceInThread(data, note));
      void client.invalidateQueries({ queryKey: queryKeys.notes.revisions(note.id) });
    },

    onError(error) {
      if (!(error instanceof ApiError)) {
        notify.error('That change was not saved', 'Try again.');
        return;
      }
      switch (error.code) {
        case 'NOTE_REVISION_CONFLICT':
          void client.invalidateQueries({ queryKey: key });
          return; // The editor explains this one inline.
        case 'NOTE_NOT_FOUND':
          void client.invalidateQueries({ queryKey: key });
          notify.error('That note no longer exists', 'It was deleted while you were editing.');
          return;
        case 'NOT_NOTE_AUTHOR':
          notify.error(
            'That note is not yours',
            'Only its author or an administrator can change it.',
          );
          return;
        default:
          notify.error('That change was not saved', error.detailOrMessage);
      }
    },
  });
}

export function useDeleteNote(messageId: string) {
  const client = useQueryClient();
  const key = queryKeys.notes.thread(messageId);

  return useMutation({
    mutationFn: (noteId: string) => deleteNote(noteId),

    onSuccess(_void, noteId) {
      client.setQueryData<NoteThread>(key, (data) => removeFromThread(data, noteId));
      client.removeQueries({ queryKey: queryKeys.notes.revisions(noteId) });
      notify.success('Note deleted');
    },

    onError(error, noteId) {
      if (error instanceof ApiError && error.code === 'NOTE_NOT_FOUND') {
        // Already gone — someone else deleted it first. The outcome is the one
        // that was asked for, so say so rather than reporting a failure.
        client.setQueryData<NoteThread>(key, (data) => removeFromThread(data, noteId));
        notify.info('That note was already deleted');
        return;
      }
      notify.error(
        'That note was not deleted',
        error instanceof ApiError ? error.detailOrMessage : 'Try again.',
      );
    },
  });
}

/** A note's earlier versions, oldest first. Fetched only when the disclosure opens. */
export function useNoteRevisions(noteId: string, enabled: boolean) {
  const query = useInfiniteQuery<
    ReviewerNoteRevisionPage,
    Error,
    InfiniteData<ReviewerNoteRevisionPage, number>,
    ReturnType<typeof queryKeys.notes.revisions>,
    number
  >({
    queryKey: queryKeys.notes.revisions(noteId),
    enabled,
    initialPageParam: 1 as number,
    queryFn: ({ pageParam, signal }) => fetchNoteRevisions(noteId, pageParam, signal),
    getNextPageParam: (last) => (last.meta.has_next ? last.meta.page + 1 : undefined),
  });

  const revisions = query.data?.pages.flatMap((page) => page.items) ?? [];
  return { ...query, revisions };
}
