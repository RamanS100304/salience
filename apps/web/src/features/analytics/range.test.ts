import { describe, expect, it } from 'vitest';

import {
  addDays,
  bucketLabel,
  bucketLongLabel,
  describeRange,
  hrefWith,
  isIsoDate,
  rangeDates,
  readGranularity,
  readRange,
  todayIn,
} from './range';

const params = (query: string) => new URLSearchParams(query);

describe('isIsoDate', () => {
  it.each(['2026-09-01', '2024-02-29', '2026-12-31'])('accepts %s', (value) => {
    expect(isIsoDate(value)).toBe(true);
  });
  it.each(['2026-02-30', '2025-02-29', '2026-13-01', '2026-9-1', '01-09-2026', '', null])(
    'refuses %s',
    (value) => {
      expect(isIsoDate(value)).toBe(false);
    },
  );
});

describe('readRange', () => {
  it('defaults to the last thirty days', () => {
    expect(readRange(params(''))).toEqual({ kind: 'preset', preset: '30d' });
  });
  it('reads a preset', () => {
    expect(readRange(params('range=7d'))).toEqual({ kind: 'preset', preset: '7d' });
  });
  it('falls back from an unknown preset rather than failing the page', () => {
    expect(readRange(params('range=10y'))).toEqual({ kind: 'preset', preset: '30d' });
  });
  it('prefers a valid custom range to a preset', () => {
    expect(readRange(params('range=7d&from=2026-09-01&to=2026-09-30'))).toEqual({
      kind: 'custom',
      from: '2026-09-01',
      to: '2026-09-30',
    });
  });
  it.each(['from=2026-09-30&to=2026-09-01', 'from=2026-09-01', 'from=2026-02-30&to=2026-03-01'])(
    'ignores a custom range that is not one: %s',
    (query) => {
      expect(readRange(params(query)).kind).toBe('preset');
    },
  );
});

describe('readGranularity', () => {
  it('reads a known one and ignores anything else', () => {
    expect(readGranularity(params('granularity=week'))).toBe('week');
    expect(readGranularity(params('granularity=year'))).toBeUndefined();
    expect(readGranularity(params(''))).toBeUndefined();
  });
});

describe('dates', () => {
  it('adds days across a month and a leap day', () => {
    expect(addDays('2026-09-30', 1)).toBe('2026-10-01');
    expect(addDays('2024-03-01', -1)).toBe('2024-02-29');
    expect(addDays('2026-10-07', -29)).toBe('2026-09-08');
  });

  it("is today in the reader's zone, not the server's", () => {
    // 19:00 UTC on 6 October is 00:30 on 7 October in India.
    const now = new Date('2026-10-06T19:00:00Z');
    expect(todayIn('Asia/Kolkata', now)).toBe('2026-10-07');
    expect(todayIn('UTC', now)).toBe('2026-10-06');
    expect(todayIn('America/Los_Angeles', now)).toBe('2026-10-06');
  });

  it('turns a preset into inclusive dates ending today', () => {
    expect(rangeDates({ kind: 'preset', preset: '7d' }, '2026-10-07')).toEqual({
      from: '2026-10-01',
      to: '2026-10-07',
    });
    expect(rangeDates({ kind: 'preset', preset: '1y' }, '2026-10-07').from).toBe('2025-10-08');
  });

  it('passes a custom range through', () => {
    expect(rangeDates({ kind: 'custom', from: '2026-01-01', to: '2026-01-31' }, 'x')).toEqual({
      from: '2026-01-01',
      to: '2026-01-31',
    });
  });
});

describe('hrefWith', () => {
  it('keeps other parameters and never holds two answers', () => {
    const current = params('range=7d&granularity=week&turn=3');
    expect(
      hrefWith('/analytics', current, {
        range: { kind: 'custom', from: '2026-09-01', to: '2026-09-30' },
      }),
    ).toBe('/analytics?granularity=week&turn=3&from=2026-09-01&to=2026-09-30');
    expect(
      hrefWith('/analytics', params('from=2026-09-01&to=2026-09-30'), {
        range: { kind: 'preset', preset: '90d' },
      }),
    ).toBe('/analytics?range=90d');
  });

  it('writes nothing for the default, so the plain address is the default', () => {
    expect(
      hrefWith('/dashboard', params('range=7d'), { range: { kind: 'preset', preset: '30d' } }),
    ).toBe('/dashboard');
  });

  it('sets and clears the granularity', () => {
    expect(hrefWith('/analytics', params(''), { granularity: 'month' })).toBe(
      '/analytics?granularity=month',
    );
    expect(hrefWith('/analytics', params('granularity=month'), { granularity: null })).toBe(
      '/analytics',
    );
  });
});

describe('labels', () => {
  // October to August only: ICU versions disagree on September in en-GB
  // ("Sep" or "Sept"), and the app formats with whatever the runtime's ICU says.
  it('describes a range', () => {
    expect(
      describeRange({
        start_date: '2026-10-08',
        end_date: '2026-11-06',
        days: 30,
        timezone: 'Asia/Kolkata',
        granularity: 'day',
        max_days: 731,
      }),
    ).toBe('8 Oct – 6 Nov 2026 · 30 days');
    expect(
      describeRange({
        start_date: '2025-10-08',
        end_date: '2026-10-07',
        days: 365,
        timezone: 'UTC',
        granularity: 'month',
        max_days: 731,
      }),
    ).toBe('8 Oct 2025 – 7 Oct 2026 · 365 days');
  });

  it('names buckets by granularity, never shifted by a zone', () => {
    expect(bucketLabel('2026-10-01', 'day')).toBe('1 Oct');
    expect(bucketLabel('2026-08-31', 'week')).toBe('w/c 31 Aug');
    expect(bucketLabel('2026-10-01', 'month')).toBe('Oct 2026');
    expect(bucketLongLabel('2026-08-31', 'week')).toBe('Week starting 31 Aug 2026');
  });
});
