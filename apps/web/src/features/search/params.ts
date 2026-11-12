import { EMOTION_ORDER, RISK_ORDER } from '@/lib/design/tokens';
import { DEFAULT_PAGE_SIZE, PAGE_SIZE_OPTIONS } from '@/lib/table/state';
import type { Emotion, ReviewState, RiskLevel, SearchSort } from '@/types/api';

/**
 * The search page's state, and the address it lives in (M8, ADR-076).
 *
 * Everything a search is — the words, every facet, the order and the page — is
 * in the query string, so a search is a link: it can be bookmarked, sent to a
 * colleague, and walked back with the browser. The names are the API's own
 * (`risk`, `emotion`, `uncertain`, `review`, `author`, `tag`, `from`, `to`,
 * `sort`), repeated for several values, so the page can hand the address to the
 * API almost unchanged.
 *
 * Every value is validated on the way in. A hand-edited `?risk=Severe` or
 * `?page=-3` produces a sane search, not a 422 from the API: an unknown value
 * is dropped, and the page says what it searched for (`AppliedSearch`).
 */

export const SEARCH_PARAM = {
  q: 'q',
  risk: 'risk',
  emotion: 'emotion',
  uncertain: 'uncertain',
  review: 'review',
  author: 'author',
  tag: 'tag',
  from: 'from',
  to: 'to',
  sort: 'sort',
  page: 'page',
  pageSize: 'page_size',
} as const;

export const SEARCH_SORTS: readonly SearchSort[] = ['relevance', 'newest', 'oldest'];
export const REVIEW_STATES: readonly ReviewState[] = ['awaiting', 'reviewed'];

/** As the API caps them (`SEARCH_FACET_MAX_VALUES`, `SEARCH_QUERY_MAX_CHARS`). */
const MAX_VALUES = 20;
const MAX_QUERY_CHARS = 200;
const MAX_TAG_CHARS = 40;

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const ISO_DATE = /^(\d{4})-(\d{2})-(\d{2})$/;

export interface SearchState {
  q: string;
  risk: RiskLevel[];
  emotion: Emotion[];
  uncertain: boolean;
  review: ReviewState | null;
  author: string[];
  tag: string[];
  from: string | null;
  to: string | null;
  /** `null`: the API's default (relevance with words, newest without). */
  sort: SearchSort | null;
  page: number;
  pageSize: number;
}

export const EMPTY_SEARCH: SearchState = {
  q: '',
  risk: [],
  emotion: [],
  uncertain: false,
  review: null,
  author: [],
  tag: [],
  from: null,
  to: null,
  sort: null,
  page: 1,
  pageSize: DEFAULT_PAGE_SIZE,
};

/** The minimal read surface of `URLSearchParams` and Next's read-only version. */
export interface SearchParamsLike {
  get(name: string): string | null;
  getAll(name: string): string[];
}

export function isIsoDate(value: string | null | undefined): value is string {
  const match = value ? ISO_DATE.exec(value) : null;
  if (!match) return false;
  const [, y, m, d] = match.map(Number) as [number, number, number, number];
  const date = new Date(Date.UTC(y, m - 1, d));
  return date.getUTCFullYear() === y && date.getUTCMonth() === m - 1 && date.getUTCDate() === d;
}

/** Each value once, in the order first given, at most the API's cap. */
function distinct<T>(values: readonly T[], key: (value: T) => string = String): T[] {
  const seen = new Set<string>();
  const kept: T[] = [];
  for (const value of values) {
    const k = key(value);
    if (seen.has(k)) continue;
    seen.add(k);
    kept.push(value);
    if (kept.length === MAX_VALUES) break;
  }
  return kept;
}

function oneOf<T extends string>(allowed: readonly T[], value: string | null): T | null {
  return value !== null && (allowed as readonly string[]).includes(value) ? (value as T) : null;
}

function positiveInt(value: string | null, fallback: number): number {
  const parsed = Number.parseInt(value ?? '', 10);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : fallback;
}

/** The words as the API will read them: one space between, trimmed, capped. */
export function normaliseWords(value: string): string {
  return value.split(/\s+/).filter(Boolean).join(' ').slice(0, MAX_QUERY_CHARS);
}

/**
 * A page's `searchParams` as `URLSearchParams`, every repeated value kept.
 *
 * `lib/table/search-params.toSearchParams` keeps the first value of a repeated
 * key, which is right for the pages it serves and wrong here: `?risk=High&
 * risk=Low` is two values of one facet. Found by the browser pass, where the
 * page searched High alone (module record §2).
 */
export function fromPageSearchParams(
  input: Record<string, string | string[] | undefined> | undefined,
): URLSearchParams {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(input ?? {})) {
    for (const item of Array.isArray(value) ? value : value === undefined ? [] : [value]) {
      params.append(key, item);
    }
  }
  return params;
}

export function readSearchState(params: SearchParamsLike): SearchState {
  const pageSize = positiveInt(params.get(SEARCH_PARAM.pageSize), DEFAULT_PAGE_SIZE);
  const from = params.get(SEARCH_PARAM.from);
  const to = params.get(SEARCH_PARAM.to);
  const validFrom = isIsoDate(from) ? from : null;
  const validTo = isIsoDate(to) ? to : null;
  return {
    q: normaliseWords(params.get(SEARCH_PARAM.q) ?? ''),
    risk: distinct(
      params
        .getAll(SEARCH_PARAM.risk)
        .filter((v): v is RiskLevel => (RISK_ORDER as readonly string[]).includes(v)),
    ),
    emotion: distinct(
      params
        .getAll(SEARCH_PARAM.emotion)
        .filter((v): v is Emotion => (EMOTION_ORDER as readonly string[]).includes(v)),
    ),
    uncertain: params.get(SEARCH_PARAM.uncertain) === 'true',
    review: oneOf(REVIEW_STATES, params.get(SEARCH_PARAM.review)),
    author: distinct(
      params.getAll(SEARCH_PARAM.author).filter((v) => UUID.test(v)),
      (v) => v.toLowerCase(),
    ),
    tag: distinct(
      params
        .getAll(SEARCH_PARAM.tag)
        .map((v) => v.trim())
        .filter((v) => v.length > 0 && v.length <= MAX_TAG_CHARS),
      (v) => v.toLocaleLowerCase(),
    ),
    // A range that ends before it starts keeps its start only, rather than
    // asking the API for a 422.
    from: validFrom,
    to: validTo && (!validFrom || validTo >= validFrom) ? validTo : null,
    sort: oneOf(SEARCH_SORTS, params.get(SEARCH_PARAM.sort)),
    page: positiveInt(params.get(SEARCH_PARAM.page), 1),
    pageSize: PAGE_SIZE_OPTIONS.includes(pageSize) ? pageSize : DEFAULT_PAGE_SIZE,
  };
}

/** Whether the state asks for anything. With nothing asked, the page searches nothing. */
export function hasCriteria(state: SearchState): boolean {
  return (
    state.q.length > 0 ||
    state.risk.length > 0 ||
    state.emotion.length > 0 ||
    state.uncertain ||
    state.review !== null ||
    state.author.length > 0 ||
    state.tag.length > 0 ||
    state.from !== null ||
    state.to !== null
  );
}

/** How many facets are set: what "Clear filters" would clear. The words are not a facet. */
export function activeFacetCount(state: SearchState): number {
  return (
    state.risk.length +
    state.emotion.length +
    (state.uncertain ? 1 : 0) +
    (state.review ? 1 : 0) +
    state.author.length +
    state.tag.length +
    (state.from ? 1 : 0) +
    (state.to ? 1 : 0)
  );
}

/**
 * The query string for a state, leaving defaults out, so the shortest
 * address names a search and two equal searches have one address.
 */
export function searchQuery(state: SearchState): string {
  const params = new URLSearchParams();
  if (state.q) params.set(SEARCH_PARAM.q, state.q);
  for (const level of RISK_ORDER) {
    if (state.risk.includes(level)) params.append(SEARCH_PARAM.risk, level);
  }
  for (const emotion of EMOTION_ORDER) {
    if (state.emotion.includes(emotion)) params.append(SEARCH_PARAM.emotion, emotion);
  }
  if (state.uncertain) params.set(SEARCH_PARAM.uncertain, 'true');
  if (state.review) params.set(SEARCH_PARAM.review, state.review);
  for (const id of state.author) params.append(SEARCH_PARAM.author, id);
  for (const name of state.tag) params.append(SEARCH_PARAM.tag, name);
  if (state.from) params.set(SEARCH_PARAM.from, state.from);
  if (state.to) params.set(SEARCH_PARAM.to, state.to);
  if (state.sort) params.set(SEARCH_PARAM.sort, state.sort);
  if (state.page > 1) params.set(SEARCH_PARAM.page, String(state.page));
  if (state.pageSize !== DEFAULT_PAGE_SIZE) {
    params.set(SEARCH_PARAM.pageSize, String(state.pageSize));
  }
  return params.toString();
}

/** `/search` with this state. */
export function searchHref(state: SearchState): string {
  const query = searchQuery(state);
  return query ? `/search?${query}` : '/search';
}

/**
 * A change to the search. Any change but the page goes back to page one: page
 * four of a different search is not a place anyone meant to go.
 */
export function withChange(state: SearchState, change: Partial<SearchState>): SearchState {
  const page = change.page ?? 1;
  return { ...state, ...change, page };
}

/** Every facet cleared; the words, the order and the page size are kept. */
export function withoutFacets(state: SearchState): SearchState {
  return {
    ...EMPTY_SEARCH,
    q: state.q,
    sort: state.sort,
    pageSize: state.pageSize,
  };
}

/** Add or remove one value of a many-valued facet. */
export function toggled<T>(values: readonly T[], value: T): T[] {
  return values.includes(value) ? values.filter((v) => v !== value) : [...values, value];
}

/** The API's query for a state, with the reader's zone for the dates (ADR-055). */
export function apiQuery(state: SearchState, timeZone: string | undefined): string {
  const params = new URLSearchParams(searchQuery({ ...state, page: 1 }));
  params.set('page', String(state.page));
  params.set('page_size', String(state.pageSize));
  if (timeZone) params.set('tz', timeZone);
  return params.toString();
}

/** Where a found message is read: its conversation, opened at it (ADR-047). */
export function messageHref(hit: {
  person_id: string;
  session_id: string;
  sequence_no: number;
}): string {
  return `/persons/${hit.person_id}/sessions/${hit.session_id}?turn=${hit.sequence_no}`;
}
