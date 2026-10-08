'use client';

import { useInfiniteQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { useRouter } from 'next/navigation';
import * as React from 'react';

import { ApiError } from '@/lib/api/problem';
import { queryKeys } from '@/lib/query/keys';
import { notify } from '@/lib/toast';
import type { Message, MessageCreate, MessageUpdate, TranscriptPage } from '@/types/api';

import { type TranscriptData, withMessageUpdate } from '../cache';
import {
  TRANSCRIPT_PAGE_SIZE,
  appendMessage,
  deleteMessage,
  fetchTranscriptSlice,
  optimisticId,
  updateMessage,
} from '../api';

/**
 * The transcript, and every mutation that changes it.
 *
 * This is the one place in M3 where React Query owns server state instead of a
 * Server Action revalidating a route, and the reason is specific: a transcript
 * is cursor-paginated and appended to. `revalidatePath` would discard every
 * loaded slice and the reader's position in order to re-fetch turns the browser
 * already had — on a four-hundred-turn conversation that is several requests
 * and a visible jump, on every message sent.
 *
 * Cursors rather than page numbers, because a conversation grows while it is
 * being read: offset pagination over an append-only feed silently repeats or
 * skips turns exactly when the composer is in use (M3 §5.8).
 */

/**
 * @param initialPage the first slice, already fetched on the server, so the
 *   transcript paints with the page rather than after it.
 */
export function useTranscript(sessionId: string, initialPage: TranscriptPage) {
  const query = useInfiniteQuery({
    queryKey: queryKeys.transcript.forSession(sessionId),
    initialPageParam: null as string | null,
    queryFn: ({ pageParam, signal }) =>
      fetchTranscriptSlice(sessionId, { cursor: pageParam, limit: TRANSCRIPT_PAGE_SIZE, signal }),
    getNextPageParam: (lastPage) => (lastPage.meta.has_more ? lastPage.meta.next_cursor : null),
    initialData: { pages: [initialPage], pageParams: [null] },
  });

  const messages = React.useMemo(
    () => query.data?.pages.flatMap((page) => page.items) ?? [],
    [query.data],
  );

  return { ...query, messages };
}

/** Mutate the cached pages without rebuilding the envelope by hand each time. */
function mapPages(
  data: TranscriptData | undefined,
  transform: (items: Message[], isLastPage: boolean) => Message[],
): TranscriptData | undefined {
  if (!data) return data;

  return {
    ...data,
    pages: data.pages.map((page, index) => ({
      ...page,
      items: transform(page.items, index === data.pages.length - 1),
    })),
  };
}

// ----------------------------------------------------------------- append --

export interface AppendVariables {
  input: MessageCreate;
  /**
   * Minted by the caller, once per submission.
   *
   * Per *intent*, never per attempt: a key generated inside a retry makes every
   * retry a fresh create and defeats the mechanism it exists for.
   */
  idempotencyKey: string;
}

export function useAppendMessage(sessionId: string) {
  const client = useQueryClient();
  const router = useRouter();
  const queryKey = queryKeys.transcript.forSession(sessionId);

  return useMutation({
    mutationFn: ({ input, idempotencyKey }: AppendVariables) =>
      appendMessage(sessionId, input, idempotencyKey),

    async onMutate({ input, idempotencyKey }) {
      await client.cancelQueries({ queryKey });
      const previous = client.getQueryData<TranscriptData>(queryKey);

      const lastPage = previous?.pages.at(-1);
      const lastMessage = lastPage?.items.at(-1);
      const now = new Date().toISOString();

      const placeholder: Message = {
        id: optimisticId(idempotencyKey),
        session_id: sessionId,
        // One past whatever is loaded. The real number is allocated under a row
        // lock on the conversation and can differ if someone else appends at the
        // same moment — which is precisely why this row is replaced by the
        // server's rather than merely confirmed.
        sequence_no: (lastMessage?.sequence_no ?? 0) + 1,
        speaker: input.speaker ?? 'SUBJECT',
        content: input.content,
        sent_at: input.sent_at ?? now,
        created_at: now,
        updated_at: now,
      };

      client.setQueryData<TranscriptData>(queryKey, (data) =>
        mapPages(data, (items, isLastPage) => (isLastPage ? [...items, placeholder] : items)),
      );

      return { previous, placeholderId: placeholder.id };
    },

    onError(error, _variables, context) {
      if (context?.previous) client.setQueryData(queryKey, context.previous);

      if (error instanceof ApiError && error.code === 'SESSION_CLOSED') {
        notify.error(
          'This conversation is closed',
          'Reopen it to add messages. Closing is what makes its figures final.',
        );
        return;
      }
      notify.error(
        'That message was not saved',
        error instanceof ApiError ? error.detailOrMessage : 'Try sending it again.',
      );
    },

    onSuccess(result, _variables, context) {
      const hasUnloadedSlices = client.getQueryData<TranscriptData>(queryKey)?.pages.at(-1)
        ?.meta.has_more;

      if (hasUnloadedSlices) {
        // The placeholder sat at the end of what was *loaded*, which is not the
        // end of the conversation. Re-reading the loaded slices is the only way
        // to put the new turn in its real position, and it costs one request
        // per loaded slice rather than a guess that could be wrong.
        void client.invalidateQueries({ queryKey });
      } else {
        client.setQueryData<TranscriptData>(queryKey, (data) =>
          mapPages(data, (items, isLastPage) => {
            const without = items.filter((message) => message.id !== context?.placeholderId);
            if (!isLastPage) return without;
            // A replay (200) means this turn is already in the transcript
            // somewhere; adding it again would duplicate it on screen.
            return without.some((message) => message.id === result.message.id)
              ? without
              : [...without, result.message];
          }),
        );
      }

      // The conversation's `message_count` is rendered on the server. Refresh
      // the route so the header agrees with the transcript, without discarding
      // the client cache the way a full navigation would.
      router.refresh();
    },
  });
}

// ------------------------------------------------------------------- edit --

export function useUpdateMessage(sessionId: string) {
  const client = useQueryClient();
  const queryKey = queryKeys.transcript.forSession(sessionId);

  return useMutation({
    mutationFn: ({ messageId, patch }: { messageId: string; patch: MessageUpdate }) =>
      updateMessage(messageId, patch),

    onSuccess(updated) {
      // Merged, not replaced: the response is a plain `Message`, and the cached
      // item also carries its analysis, tags and note count (see `withMessageUpdate`).
      client.setQueryData<TranscriptData>(queryKey, (data) => withMessageUpdate(data, updated));
      notify.success('Turn updated');
    },

    onError(error) {
      notify.error(
        'That change was not saved',
        error instanceof ApiError ? error.detailOrMessage : undefined,
      );
    },
  });
}

// ----------------------------------------------------------------- delete --

export function useDeleteMessage(sessionId: string) {
  const client = useQueryClient();
  const router = useRouter();
  const queryKey = queryKeys.transcript.forSession(sessionId);

  return useMutation({
    mutationFn: (messageId: string) => deleteMessage(messageId),

    async onMutate(messageId) {
      await client.cancelQueries({ queryKey });
      const previous = client.getQueryData<TranscriptData>(queryKey);

      client.setQueryData<TranscriptData>(queryKey, (data) =>
        mapPages(data, (items) => items.filter((message) => message.id !== messageId)),
      );

      return { previous };
    },

    onError(error, _messageId, context) {
      if (context?.previous) client.setQueryData(queryKey, context.previous);
      notify.error(
        'That message was not deleted',
        error instanceof ApiError ? error.detailOrMessage : undefined,
      );
    },

    onSuccess() {
      // The turn keeps its sequence number for good: reissuing it would let a
      // new turn occupy a position an earlier report already described
      // (ADR-028). Nothing renumbers, so nothing else has to be refetched.
      notify.success('Turn deleted');
      router.refresh();
    },
  });
}
