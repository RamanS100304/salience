import { describe, expect, it } from 'vitest';

import {
  DEFAULT_PAGE_SIZE,
  nextSortState,
  pageRange,
  pagePatch,
  pageSizePatch,
  patchQuery,
  readTableState,
  sortPatch,
} from './state';

const params = (query: string) => new URLSearchParams(query);

describe('readTableState', () => {
  it('applies defaults for an empty query', () => {
    expect(readTableState(params(''))).toEqual({
      page: 1,
      pageSize: DEFAULT_PAGE_SIZE,
      sort: null,
    });
  });

  it('reads a complete state', () => {
    expect(readTableState(params('page=3&page_size=50&sort=created_at&dir=desc'))).toEqual({
      page: 3,
      pageSize: 50,
      sort: { field: 'created_at', direction: 'desc' },
    });
  });

  it('rejects hostile values rather than passing them to the API', () => {
    // A URL is user input. None of these may reach a database offset.
    const state = readTableState(params('page=-4&page_size=100000&dir=sideways&sort=risk'));
    expect(state.page).toBe(1);
    expect(state.pageSize).toBe(DEFAULT_PAGE_SIZE);
    expect(state.sort).toEqual({ field: 'risk', direction: 'asc' });
  });

  it('honours caller defaults', () => {
    const state = readTableState(params(''), {
      pageSize: 10,
      sort: { field: 'sent_at', direction: 'desc' },
    });
    expect(state.pageSize).toBe(10);
    expect(state.sort).toEqual({ field: 'sent_at', direction: 'desc' });
  });
});

describe('nextSortState', () => {
  it('cycles ascending, descending, then unsorted', () => {
    const first = nextSortState(null, 'risk');
    expect(first).toEqual({ field: 'risk', direction: 'asc' });

    const second = nextSortState(first, 'risk');
    expect(second).toEqual({ field: 'risk', direction: 'desc' });

    // The third click restores the API's natural ordering, which for a
    // conversation timeline is the only correct one.
    expect(nextSortState(second, 'risk')).toBeNull();
  });

  it('starts a new column ascending regardless of the previous one', () => {
    expect(nextSortState({ field: 'risk', direction: 'desc' }, 'emotion')).toEqual({
      field: 'emotion',
      direction: 'asc',
    });
  });
});

describe('patchQuery', () => {
  it('sets, replaces and removes parameters', () => {
    expect(patchQuery(params('page=2&sort=risk'), { page: null, dir: 'desc' })).toBe(
      'dir=desc&sort=risk',
    );
  });

  it('preserves unrelated parameters', () => {
    // Filters set by another feature must survive a page change.
    expect(patchQuery(params('emotion=Despair'), pagePatch(3))).toBe('emotion=Despair&page=3');
  });

  it('produces a stable string for the same view', () => {
    expect(patchQuery(params('b=2&a=1'), {})).toBe(patchQuery(params('a=1&b=2'), {}));
  });
});

describe('patches', () => {
  it('omits implied defaults so URLs stay short', () => {
    expect(pagePatch(1)).toEqual({ page: null });
    expect(pageSizePatch(DEFAULT_PAGE_SIZE)).toEqual({ page_size: null, page: null });
  });

  it('returns to the first page whenever the view changes shape', () => {
    expect(sortPatch({ field: 'risk', direction: 'asc' })).toMatchObject({ page: null });
    expect(pageSizePatch(50)).toMatchObject({ page: null });
  });
});

describe('pageRange', () => {
  it('describes a middle page', () => {
    const range = pageRange({ page: 2, pageSize: 25, sort: null }, 312);
    expect(range).toMatchObject({
      from: 26,
      to: 50,
      pageCount: 13,
      hasPrevious: true,
      hasNext: true,
    });
  });

  it('handles an empty result without producing "1–0 of 0"', () => {
    expect(pageRange({ page: 1, pageSize: 25, sort: null }, 0)).toMatchObject({
      from: 0,
      to: 0,
      pageCount: 1,
      hasPrevious: false,
      hasNext: false,
    });
  });

  it('clamps a page beyond the end', () => {
    const range = pageRange({ page: 99, pageSize: 25, sort: null }, 30);
    expect(range).toMatchObject({ from: 26, to: 30, hasNext: false });
  });
});
