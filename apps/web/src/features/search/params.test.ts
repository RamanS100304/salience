import { describe, expect, it } from 'vitest';

import {
  EMPTY_SEARCH,
  activeFacetCount,
  apiQuery,
  fromPageSearchParams,
  hasCriteria,
  isIsoDate,
  messageHref,
  normaliseWords,
  readSearchState,
  searchHref,
  searchQuery,
  toggled,
  withChange,
  withoutFacets,
} from './params';

const read = (query: string) => readSearchState(new URLSearchParams(query));

describe('fromPageSearchParams', () => {
  it('keeps every value of a repeated key, as Next hands them to a page', () => {
    const params = fromPageSearchParams({
      risk: ['High', 'Medium', 'Low'],
      q: 'x',
      gone: undefined,
    });
    expect(params.getAll('risk')).toEqual(['High', 'Medium', 'Low']);
    expect(readSearchState(params).risk).toEqual(['High', 'Medium', 'Low']);
    expect(params.has('gone')).toBe(false);
  });
});

describe('readSearchState', () => {
  it('reads every facet the API takes, repeated for several values', () => {
    const state = read(
      'q=trapped&risk=High&risk=Low&emotion=Despair&uncertain=true&review=awaiting' +
        '&author=0190aaaa-0000-7000-8000-000000000001&tag=follow-up&tag=sleep' +
        '&from=2026-09-01&to=2026-09-30&sort=oldest&page=3&page_size=50',
    );
    expect(state).toEqual({
      q: 'trapped',
      risk: ['High', 'Low'],
      emotion: ['Despair'],
      uncertain: true,
      review: 'awaiting',
      author: ['0190aaaa-0000-7000-8000-000000000001'],
      tag: ['follow-up', 'sleep'],
      from: '2026-09-01',
      to: '2026-09-30',
      sort: 'oldest',
      page: 3,
      pageSize: 50,
    });
  });

  it('drops what the API would refuse instead of passing it on', () => {
    const state = read(
      'risk=Severe&emotion=Rage&review=done&author=not-a-uuid&tag=%20%20&tag=' +
        'x'.repeat(41) +
        '&from=2026-02-30&to=yesterday&sort=best&page=-3&page_size=7&uncertain=1',
    );
    expect(state).toEqual(EMPTY_SEARCH);
  });

  it('keeps each value once, tags and ids case-insensitively', () => {
    const state = read(
      'risk=High&risk=High&tag=Sleep&tag=SLEEP&author=0190AAAA-0000-7000-8000-000000000001' +
        '&author=0190aaaa-0000-7000-8000-000000000001',
    );
    expect(state.risk).toEqual(['High']);
    expect(state.tag).toEqual(['Sleep']);
    expect(state.author).toHaveLength(1);
  });

  it('caps a facet at twenty values, as the API does', () => {
    const ids = Array.from(
      { length: 25 },
      (_, i) => `0190aaaa-0000-7000-8000-${String(i).padStart(12, '0')}`,
    );
    expect(read(ids.map((id) => `author=${id}`).join('&')).author).toHaveLength(20);
  });

  it('keeps the start of a range that ends before it starts', () => {
    const state = read('from=2026-09-10&to=2026-09-01');
    expect([state.from, state.to]).toEqual(['2026-09-10', null]);
  });

  it('reads the words as the API will', () => {
    expect(read('q=%20%20so%20%20%20trapped%20').q).toBe('so trapped');
    expect(normaliseWords('a'.repeat(250))).toHaveLength(200);
  });
});

describe('the address', () => {
  it('round-trips, with defaults left out and values in vocabulary order', () => {
    const state = withChange(EMPTY_SEARCH, {
      q: 'helps',
      risk: ['Low', 'High'],
      emotion: ['Hope', 'Despair'],
      uncertain: true,
      tag: ['sleep'],
      page: 2,
    });
    const query = searchQuery(state);
    expect(query).toBe(
      'q=helps&risk=High&risk=Low&emotion=Despair&emotion=Hope&uncertain=true&tag=sleep&page=2',
    );
    expect(readSearchState(new URLSearchParams(query))).toEqual({
      ...state,
      risk: ['High', 'Low'],
      emotion: ['Despair', 'Hope'],
    });
    expect(searchHref(EMPTY_SEARCH)).toBe('/search');
  });

  it('goes back to page one on any change but the page', () => {
    const onPage4 = { ...EMPTY_SEARCH, q: 'x', page: 4 };
    expect(withChange(onPage4, { risk: ['High'] }).page).toBe(1);
    expect(withChange(onPage4, { page: 5 }).page).toBe(5);
  });

  it('clears the facets and keeps the words, the order and the page size', () => {
    const state = {
      ...EMPTY_SEARCH,
      q: 'x',
      risk: ['High' as const],
      sort: 'oldest' as const,
      pageSize: 50,
      page: 3,
    };
    expect(withoutFacets(state)).toEqual({ ...EMPTY_SEARCH, q: 'x', sort: 'oldest', pageSize: 50 });
  });

  it('asks the API with the page, its size and the reader’s zone', () => {
    const query = new URLSearchParams(
      apiQuery({ ...EMPTY_SEARCH, q: 'x', page: 2 }, 'Asia/Calcutta'),
    );
    expect(Object.fromEntries(query)).toEqual({
      q: 'x',
      page: '2',
      page_size: '25',
      tz: 'Asia/Calcutta',
    });
  });

  it('opens a found message in its conversation, selected', () => {
    expect(messageHref({ person_id: 'p', session_id: 's', sequence_no: 7 })).toBe(
      '/persons/p/sessions/s?turn=7',
    );
  });
});

describe('what is asked', () => {
  it('counts nothing until something is asked', () => {
    expect(hasCriteria(EMPTY_SEARCH)).toBe(false);
    expect(hasCriteria({ ...EMPTY_SEARCH, sort: 'oldest', pageSize: 50 })).toBe(false);
    expect(hasCriteria({ ...EMPTY_SEARCH, from: '2026-09-01' })).toBe(true);
    expect(hasCriteria({ ...EMPTY_SEARCH, q: 'x' })).toBe(true);
  });

  it('counts facets, not words', () => {
    expect(activeFacetCount({ ...EMPTY_SEARCH, q: 'x' })).toBe(0);
    expect(
      activeFacetCount({
        ...EMPTY_SEARCH,
        risk: ['High', 'Low'],
        uncertain: true,
        to: '2026-09-01',
      }),
    ).toBe(4);
  });

  it('toggles one value of a facet', () => {
    expect(toggled(['High'], 'Low')).toEqual(['High', 'Low']);
    expect(toggled(['High', 'Low'], 'High')).toEqual(['Low']);
  });

  it('knows a real date', () => {
    expect(isIsoDate('2028-02-29')).toBe(true);
    expect(isIsoDate('2026-02-29')).toBe(false);
    expect(isIsoDate('2026-9-1')).toBe(false);
  });
});
