import type { SortDirection, SortState } from '@/types/domain';

/**
 * Table state lives in the URL.
 *
 * Sort order, page, and page size are query parameters rather than component
 * state, and that is a deliberate architectural choice rather than a stylistic
 * one. It buys four things that local state cannot:
 *
 * 1. A filtered, sorted view is a link. Someone can paste "the high-risk
 *    messages in this session, newest first" into a review thread.
 * 2. The back button does what the user means.
 * 3. A reload does not silently reset the view they were reading.
 * 4. The same parameters are what the API is asked for, so server-side
 *    pagination and sorting need no second representation.
 *
 * Everything here is pure so it can be unit-tested and reused on the server,
 * where `useSearchParams` does not exist.
 */

export const TABLE_PARAM = {
  page: 'page',
  pageSize: 'page_size',
  sort: 'sort',
  direction: 'dir',
} as const;

export const DEFAULT_PAGE_SIZE = 25;
export const PAGE_SIZE_OPTIONS: readonly number[] = [10, 25, 50, 100];

export interface TableState {
  page: number;
  pageSize: number;
  sort: SortState | null;
}

export interface TableDefaults {
  pageSize?: number;
  sort?: SortState | null;
}

function toPositiveInt(value: string | null, fallback: number): number {
  const parsed = Number.parseInt(value ?? '', 10);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : fallback;
}

function toDirection(value: string | null): SortDirection | null {
  return value === 'asc' || value === 'desc' ? value : null;
}

/**
 * Read table state out of a query string.
 *
 * Every value is validated rather than trusted: a URL is user input, and
 * `?page=-4` or `?dir=sideways` must produce a sane view instead of an error
 * page or a negative offset sent to the API.
 */
export function readTableState(
  params: URLSearchParams | ReadonlyURLSearchParamsLike,
  defaults: TableDefaults = {},
): TableState {
  const { pageSize: defaultPageSize = DEFAULT_PAGE_SIZE, sort: defaultSort = null } = defaults;

  const requestedPageSize = toPositiveInt(params.get(TABLE_PARAM.pageSize), defaultPageSize);
  const sortField = params.get(TABLE_PARAM.sort);
  const direction = toDirection(params.get(TABLE_PARAM.direction));

  return {
    page: toPositiveInt(params.get(TABLE_PARAM.page), 1),
    // Clamped to the offered options so a hand-edited URL cannot ask the API
    // for fifty thousand rows.
    pageSize: PAGE_SIZE_OPTIONS.includes(requestedPageSize) ? requestedPageSize : defaultPageSize,
    sort: sortField ? { field: sortField, direction: direction ?? 'asc' } : defaultSort,
  };
}

/** The minimal read surface of Next's `ReadonlyURLSearchParams`. */
export interface ReadonlyURLSearchParamsLike {
  get(name: string): string | null;
  toString(): string;
  entries(): IterableIterator<[string, string]>;
}

/**
 * The next sort state for a header click.
 *
 * Three-way rather than two-way: ascending, descending, then back to the
 * table's natural order. A column that can only be sorted and never unsorted
 * gives the user no way back to the ordering the API chose, which for a message
 * timeline is the only correct one.
 */
export function nextSortState(current: SortState | null, field: string): SortState | null {
  if (current?.field !== field) return { field, direction: 'asc' };
  if (current.direction === 'asc') return { field, direction: 'desc' };
  return null;
}

export type QueryPatch = Record<string, string | number | null | undefined>;

/**
 * Apply a patch to a query string, dropping empty values.
 *
 * `null` removes a parameter, so a URL never accumulates `&sort=&dir=` noise as
 * the user clicks around.
 */
export function patchQuery(
  params: URLSearchParams | ReadonlyURLSearchParamsLike,
  patch: QueryPatch,
): string {
  const next = new URLSearchParams(params.toString());

  for (const [key, value] of Object.entries(patch)) {
    if (value === null || value === undefined || value === '') {
      next.delete(key);
    } else {
      next.set(key, String(value));
    }
  }

  next.sort(); // Stable ordering, so the same view is always the same URL.
  return next.toString();
}

/** The query patch that applies a sort, resetting to the first page. */
export function sortPatch(sort: SortState | null): QueryPatch {
  return {
    [TABLE_PARAM.sort]: sort?.field ?? null,
    [TABLE_PARAM.direction]: sort?.direction ?? null,
    [TABLE_PARAM.page]: null,
  };
}

/** The query patch for a page change. Page 1 is implied, never written. */
export function pagePatch(page: number): QueryPatch {
  return { [TABLE_PARAM.page]: page > 1 ? page : null };
}

/** The query patch for a page-size change. Changing size returns to page 1. */
export function pageSizePatch(pageSize: number): QueryPatch {
  return {
    [TABLE_PARAM.pageSize]: pageSize === DEFAULT_PAGE_SIZE ? null : pageSize,
    [TABLE_PARAM.page]: null,
  };
}

export interface PageRange {
  from: number;
  to: number;
  total: number;
  pageCount: number;
  hasPrevious: boolean;
  hasNext: boolean;
}

/** The "showing 26–50 of 312" arithmetic, done once. */
export function pageRange(state: TableState, total: number): PageRange {
  const pageCount = Math.max(1, Math.ceil(total / state.pageSize));
  const page = Math.min(state.page, pageCount);
  const from = total === 0 ? 0 : (page - 1) * state.pageSize + 1;
  const to = Math.min(page * state.pageSize, total);

  return {
    from,
    to,
    total,
    pageCount,
    hasPrevious: page > 1,
    hasNext: page < pageCount,
  };
}
