import type { InfiniteData } from '@tanstack/react-query';

import type { TranscriptMessage, TranscriptPage } from '@/types/api';

/**
 * Pure operations on the transcript cache (ADR-031).
 *
 * The transcript is the one client cache for a conversation's turns, and more
 * than one feature writes to it: this one when a turn is edited, the analysis
 * workspace when an analysis finishes or a tag set changes. The operations that
 * are about *a turn in the cache*, not about what changed, live here so the
 * second writer builds on the first instead of keeping its own copy of how to
 * find a message in a list of pages.
 *
 * Each takes the data and returns data. `undefined` and unknown ids pass through
 * untouched, and an unchanged result returns the *same object*, so React Query's
 * structural sharing skips the re-render and every rule is testable without a
 * QueryClient.
 */

export type TranscriptData = InfiniteData<TranscriptPage, string | null>;

type Transform = (message: TranscriptMessage) => TranscriptMessage;

/** Apply `transform` to the one message with `messageId`, wherever its page is. */
export function patchMessage(
  data: TranscriptData | undefined,
  messageId: string,
  transform: Transform,
): TranscriptData | undefined {
  if (!data) return data;

  let touched = false;
  const pages = data.pages.map((page) => {
    const index = page.items.findIndex((message) => message.id === messageId);
    if (index === -1) return page;

    const current = page.items[index];
    if (!current) return page;
    const next = transform(current);
    if (next === current) return page;

    touched = true;
    const items = page.items.slice();
    items[index] = next;
    return { ...page, items };
  });

  return touched ? { ...data, pages } : data;
}

/**
 * Merge an edited message into its cached item.
 *
 * `PATCH /messages/{id}` returns a plain `Message`, without the analysis, tags or
 * note count the transcript item carries. Replacing the item with it — which is
 * what the edit mutation did before M5b — silently drops all three, so editing a
 * turn made its risk colouring, its tags and its notes badge vanish until the
 * next full load. Spreading the update over the item keeps what the response
 * does not mention.
 */
export function withMessageUpdate(
  data: TranscriptData | undefined,
  updated: TranscriptMessage,
): TranscriptData | undefined {
  return patchMessage(data, updated.id, (message) => ({ ...message, ...updated }));
}

/** Every message currently loaded, in order. */
export function loadedMessages(data: TranscriptData | undefined): TranscriptMessage[] {
  return data?.pages.flatMap((page) => page.items) ?? [];
}
