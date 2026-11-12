'use client';

import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { useEffect, useState } from 'react';

import { queryKeys } from '@/lib/query/keys';

import { normaliseWords } from './params';

/** Loaded when the palette is first typed into (ADR-073). */
const api = () => import('./api');

/** Below this, the palette filters its own pages and actions and asks nothing. */
export const QUICK_SEARCH_MIN_CHARS = 2;
/** How long typing must pause before the palette asks. */
export const QUICK_SEARCH_DEBOUNCE_MS = 200;

/** `value`, once it has stopped changing for `delay` milliseconds. */
export function useDebounced<T>(value: T, delay: number): T {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), delay);
    return () => clearTimeout(timer);
  }, [value, delay]);
  return settled;
}

/**
 * The palette's people, conversations and messages for what is typed.
 *
 * Asked only once typing pauses and there are two characters to search for.
 * The last answer stays on screen while the next one loads, so the list does
 * not empty on every keystroke; `stale` says the list is for earlier text.
 */
export function useQuickSearch(typed: string) {
  const words = normaliseWords(typed);
  const settled = useDebounced(words, QUICK_SEARCH_DEBOUNCE_MS);
  const enabled = settled.length >= QUICK_SEARCH_MIN_CHARS;
  const query = useQuery({
    queryKey: queryKeys.search.quick(settled),
    queryFn: async ({ signal }) => (await api()).fetchQuickSearch(settled, signal),
    enabled,
    placeholderData: keepPreviousData,
    staleTime: 30_000,
    retry: false,
  });
  return {
    words,
    enabled: words.length >= QUICK_SEARCH_MIN_CHARS,
    data: enabled ? query.data : undefined,
    loading: words.length >= QUICK_SEARCH_MIN_CHARS && (settled !== words || query.isFetching),
    failed: enabled && query.isError,
    stale: query.data !== undefined && query.data.q !== words,
  };
}
