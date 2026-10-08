'use client';

import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import * as React from 'react';

import { type TranscriptData, loadedMessages, patchMessage } from '@/features/messages/cache';
import { useDebouncedValue } from '@/hooks/use-debounced-value';
import { ApiError } from '@/lib/api/problem';
import { queryKeys } from '@/lib/query/keys';
import { notify } from '@/lib/toast';
import type { Annotator, AppliedTag, Tag } from '@/types/api';

import { createTag, fetchTags, replaceMessageTags } from '../api';
import { withTags } from '../cache';
import { MAX_TAGS_PER_TURN } from '../schemas';
import { toggleOwnTag } from '../tags';

/**
 * The caller's own tag vocabulary, narrowed by what they have typed.
 *
 * The *server* does the narrowing (`q`), so a person with a thousand tags is not
 * sent a thousand to filter in the browser. The input stays responsive because
 * only the query key is debounced, and the previous list stays on screen while
 * the next one loads rather than collapsing to a spinner on every keystroke.
 */
export function useTagVocabulary(search: string) {
  const debounced = useDebouncedValue(search.trim(), 200);

  const query = useQuery({
    queryKey: queryKeys.tags.vocabulary(debounced),
    queryFn: ({ signal }) => fetchTags(debounced, signal),
    placeholderData: keepPreviousData,
    staleTime: 15_000,
  });

  return {
    ...query,
    tags: query.data?.items ?? [],
    hasMore: query.data?.meta.has_next ?? false,
    /** True while the list on screen is for an older search than the one typed. */
    settling: debounced !== search.trim() || query.isPlaceholderData,
  };
}

export function useCreateTag() {
  const client = useQueryClient();

  return useMutation({
    mutationFn: createTag,
    onSuccess() {
      void client.invalidateQueries({ queryKey: queryKeys.tags.all });
    },
    // No toast: the picker explains a `TAG_NAME_TAKEN` inline, beside the name
    // that caused it, and offers the existing tag.
  });
}

/** Whether a failed create was the caller already having a tag of that name. */
export function isTagNameTaken(error: unknown): boolean {
  return error instanceof ApiError && error.code === 'TAG_NAME_TAKEN';
}

interface Job {
  /** The caller's tag ids as the latest toggle wants them. */
  desired: readonly string[];
  /** Everyone's tags as the server last confirmed them — what a failure restores. */
  confirmed: readonly AppliedTag[];
}

function sameSet(a: readonly string[], b: readonly string[]): boolean {
  return a.length === b.length && a.every((id) => b.includes(id));
}

/**
 * Apply or remove the caller's tags on turns, optimistically.
 *
 * `PUT /messages/{id}/tags` replaces the caller's whole set, which makes naive
 * toggling unsafe in two ways: two quick toggles can reach the server out of
 * order and leave the *earlier* one as the final state, and a failure has to
 * restore something. So each turn gets a single worker. A toggle updates the
 * cache at once and records the set it wants; the worker sends that set, and when
 * a response lands it checks whether the wanted set moved in the meantime and, if
 * so, sends the new one. At most one request per turn is in flight, and the last
 * toggle always wins.
 *
 * Only the response to the *final* request is written to the cache. An
 * intermediate one would briefly undo a toggle the person has already made.
 */
export function useSetMessageTags(sessionId: string, viewer: Annotator) {
  const client = useQueryClient();
  const transcriptKey = queryKeys.transcript.forSession(sessionId);

  const jobs = React.useRef(new Map<string, Job>());
  const [saving, setSaving] = React.useState<ReadonlySet<string>>(new Set());

  const setSavingFor = React.useCallback((messageId: string, on: boolean) => {
    setSaving((current) => {
      if (current.has(messageId) === on) return current;
      const next = new Set(current);
      if (on) next.add(messageId);
      else next.delete(messageId);
      return next;
    });
  }, []);

  const drain = React.useCallback(
    async (messageId: string) => {
      const job = jobs.current.get(messageId);
      if (!job) return;
      setSavingFor(messageId, true);

      try {
        let sent: readonly string[] | null = null;
        while (sent === null || !sameSet(sent, job.desired)) {
          const ids: readonly string[] = job.desired;
          sent = ids;
          const response = await replaceMessageTags(messageId, ids);
          job.confirmed = response.tags;
          if (sameSet(job.desired, ids)) {
            client.setQueryData<TranscriptData>(transcriptKey, (data) => withTags(data, response));
          }
        }
      } catch (error) {
        client.setQueryData<TranscriptData>(transcriptKey, (data) =>
          withTags(data, { message_id: messageId, tags: [...job.confirmed] }),
        );
        if (error instanceof ApiError && error.code === 'UNKNOWN_TAGS') {
          void client.invalidateQueries({ queryKey: queryKeys.tags.all });
          notify.error('That tag no longer exists', 'Your tag list has been refreshed.');
        } else {
          notify.error(
            'Tags were not saved',
            error instanceof ApiError ? error.detailOrMessage : 'Try again.',
          );
        }
      } finally {
        jobs.current.delete(messageId);
        setSavingFor(messageId, false);
      }
    },
    [client, transcriptKey, setSavingFor],
  );

  const toggle = React.useCallback(
    (messageId: string, tag: Pick<Tag, 'id' | 'name' | 'color'>) => {
      const data = client.getQueryData<TranscriptData>(transcriptKey);
      const current = loadedMessages(data).find((message) => message.id === messageId)?.tags ?? [];

      const result = toggleOwnTag(current, tag, viewer, new Date().toISOString());
      if (!result.ok) {
        notify.error(
          'Tag limit reached',
          `A message can carry ${MAX_TAGS_PER_TURN} of your tags. Remove one to add another.`,
        );
        return;
      }

      client.setQueryData<TranscriptData>(transcriptKey, (cache) =>
        patchMessage(cache, messageId, (message) => ({ ...message, tags: result.tags })),
      );

      const existing = jobs.current.get(messageId);
      if (existing) {
        existing.desired = result.ownIds;
        return;
      }
      jobs.current.set(messageId, { desired: result.ownIds, confirmed: current });
      void drain(messageId);
    },
    [client, transcriptKey, viewer, drain],
  );

  return { toggle, saving };
}
