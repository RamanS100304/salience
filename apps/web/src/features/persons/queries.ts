import 'server-only';

import { cache } from 'react';

import { endpoints } from '@/lib/api/endpoints';
import { serverFetch } from '@/lib/api/server';
import type { Person, PersonPage, PersonSort } from '@/types/api';
import type { SortState } from '@/types/domain';

/**
 * Server-side reads for the person surfaces.
 *
 * First paint is always a Server Component (§8.1), so these are the functions
 * the pages call. Nothing here is exposed to the browser: the list is rendered
 * on the server, and the filter and sort controls change the URL rather than
 * re-fetching, which is what keeps a filtered view linkable.
 */

export interface PersonListParams {
  page: number;
  pageSize: number;
  sort: SortState<PersonSort>;
  search: string;
}

export async function listPersons(params: PersonListParams): Promise<PersonPage> {
  const query = new URLSearchParams({
    page: String(params.page),
    page_size: String(params.pageSize),
    sort: params.sort.field,
    direction: params.sort.direction,
  });
  if (params.search) query.set('search', params.search);

  return serverFetch<PersonPage>(`${endpoints.persons.list()}?${query.toString()}`);
}

/**
 * One subject.
 *
 * Request-cached, because the detail page and the session list beneath it both
 * need the subject and would otherwise each fetch it. The same reasoning as
 * `getCurrentUser`, and the same mechanism.
 *
 * A subject the caller may not read answers 404 rather than 403 (M3 §5.1), so
 * there is nothing to distinguish here: the page calls `notFound()` either way,
 * which is exactly the behaviour that keeps the endpoint from confirming which
 * pseudonymous ids exist.
 */
export const getPerson = cache(async (personId: string): Promise<Person> => {
  return serverFetch<Person>(endpoints.persons.detail(personId));
});
