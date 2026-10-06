'use client';

import { useQuery } from '@tanstack/react-query';

import { ApiError } from '@/lib/api/problem';
import { queryKeys } from '@/lib/query/keys';

import { fetchActiveModels } from '../api';

/**
 * The models running now, which is what a stored analysis is compared against to
 * decide whether it is stale (`staleness.ts`).
 *
 * Not worth retrying when refused or missing: the comparison is an enhancement,
 * and a role without `model:read` simply sees no staleness warnings rather than
 * an error on a screen that is otherwise fine. Everything else retries twice, as
 * any read does.
 *
 * Kept for a minute. Models change when the server is redeployed, not between
 * two clicks, and the places that would make this wrong sooner — an analysis
 * that completes under newer models — invalidate it themselves
 * (`use-analysis-cache.ts`).
 */
export function useActiveModels() {
  return useQuery({
    queryKey: queryKeys.analysis.models(),
    queryFn: ({ signal }) => fetchActiveModels(signal),
    staleTime: 60_000,
    retry: (failureCount, error) =>
      !(error instanceof ApiError && (error.isForbidden || error.isNotFound)) && failureCount < 2,
  });
}
