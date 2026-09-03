import type { QueryPatch, ReadonlyURLSearchParamsLike } from '@/lib/table/state';
import { TABLE_PARAM } from '@/lib/table/state';

/**
 * The free-text filter, and the bridge from a page's `searchParams` to the
 * `URLSearchParams` that `lib/table/state` reads.
 *
 * Separate from `lib/table/state` because that module is M2's and describes
 * *pagination and sorting*, which every table shares. Searching is a filter, it
 * arrived with the first list that needed one, and it is the first of several —
 * M8 adds risk, emotion, date and tag filters beside it and will extend this
 * file rather than the table's.
 */

export const SEARCH_PARAM = 'q';

/**
 * Next hands a page a plain record whose values may be arrays; every helper
 * downstream wants `URLSearchParams`. Repeated keys keep their first value,
 * because `?q=a&q=b` is a hand-edited URL rather than anything the UI produces,
 * and picking one is better than concatenating them into a search for "a,b".
 */
export function toSearchParams(
  input: Record<string, string | string[] | undefined> | undefined,
): URLSearchParams {
  const params = new URLSearchParams();
  if (!input) return params;

  for (const [key, value] of Object.entries(input)) {
    if (typeof value === 'string') params.set(key, value);
    else if (Array.isArray(value) && value[0] !== undefined) params.set(key, value[0]);
  }
  return params;
}

/** The trimmed search term, capped at the length the API accepts. */
export function readSearch(params: URLSearchParams | ReadonlyURLSearchParamsLike): string {
  return (params.get(SEARCH_PARAM) ?? '').trim().slice(0, 200);
}

/** The query patch that applies a search term, returning to the first page. */
export function searchPatch(value: string): QueryPatch {
  const term = value.trim();
  return { [SEARCH_PARAM]: term === '' ? null : term, [TABLE_PARAM.page]: null };
}

/** The query patch for any single-value filter. Changing a filter resets paging. */
export function filterPatch(name: string, value: string | null): QueryPatch {
  return { [name]: value === null || value === '' ? null : value, [TABLE_PARAM.page]: null };
}
