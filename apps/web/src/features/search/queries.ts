import 'server-only';

import { readTimeZone } from '@/features/analytics/queries';
import { endpoints } from '@/lib/api/endpoints';
import { ApiError } from '@/lib/api/problem';
import { serverFetch } from '@/lib/api/server';
import type { MessageSearchResults, SearchFacets } from '@/types/api';

import { type SearchState, apiQuery } from './params';

/**
 * Server-side reads for the search page (M8, ADR-076).
 *
 * The page is rendered on the server from its address, like every list in the
 * app: the facets write the URL, and the server asks the API for exactly that
 * search. The dates are days in the reader's zone, which comes from the cookie
 * `TimeZoneSync` writes (ADR-059); a zone the API refuses is the cookie's
 * fault, and the search is drawn in the account's zone instead of failing.
 */
export async function searchMessages(state: SearchState): Promise<MessageSearchResults> {
  const path = endpoints.search.messages();
  const zone = await readTimeZone();
  try {
    return await serverFetch<MessageSearchResults>(`${path}?${apiQuery(state, zone)}`);
  } catch (error) {
    if (
      zone &&
      error instanceof ApiError &&
      error.status === 422 &&
      error.code === 'INVALID_TIMEZONE'
    ) {
      return serverFetch<MessageSearchResults>(`${path}?${apiQuery(state, undefined)}`);
    }
    throw error;
  }
}

/** Who has written notes, and which tags are on, what the reader can read. */
export function getSearchFacets(): Promise<SearchFacets> {
  return serverFetch<SearchFacets>(endpoints.search.facets());
}
