'use client';

import { type InfiniteData, useInfiniteQuery } from '@tanstack/react-query';

import { queryKeys } from '@/lib/query/keys';
import type { Prediction, PredictionPage } from '@/types/api';

import { fetchPredictionHistory } from '../api';

/**
 * Every analysis of one turn, newest first, across model versions.
 *
 * Fetched only once the disclosure is opened (`enabled`), so selecting a turn
 * costs nothing beyond what the transcript already carried. Numbered pages
 * because the API pages this list by number, unlike the transcript.
 */
export function usePredictionHistory(messageId: string, enabled: boolean) {
  const query = useInfiniteQuery<
    PredictionPage,
    Error,
    InfiniteData<PredictionPage, number>,
    ReturnType<typeof queryKeys.analysis.history>,
    number
  >({
    queryKey: queryKeys.analysis.history(messageId),
    enabled,
    initialPageParam: 1 as number,
    queryFn: ({ pageParam, signal }) => fetchPredictionHistory(messageId, pageParam, signal),
    getNextPageParam: (last) => (last.meta.has_next ? last.meta.page + 1 : undefined),
  });

  const predictions: Prediction[] = query.data?.pages.flatMap((page) => page.items) ?? [];
  const total = query.data?.pages.at(-1)?.meta.total_items ?? null;

  return { ...query, predictions, total };
}
