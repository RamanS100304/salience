import { describe, expect, it } from 'vitest';

import { clock, dayHeading, dayKey, fullMoment } from './time';

describe('audit times', () => {
  // 18:45 UTC on 13 November is 00:15 on the 14th in India.
  const late = '2026-11-13T18:45:07Z';

  it('draws the day in the reader’s zone', () => {
    expect(dayKey(late, 'UTC')).toBe('2026-11-13');
    expect(dayKey(late, 'Asia/Kolkata')).toBe('2026-11-14');
    expect(dayHeading(late, 'Asia/Kolkata')).toBe('Saturday 14 November 2026');
  });

  it('reads the clock on twenty-four hours', () => {
    expect(clock(late, 'Asia/Kolkata')).toBe('00:15');
    expect(clock(late, 'UTC')).toBe('18:45');
  });

  it('writes the whole moment with seconds', () => {
    expect(fullMoment(late, 'Asia/Kolkata')).toBe('Saturday 14 November 2026, 00:15:07');
  });

  it('pads a single-digit day so the key sorts', () => {
    expect(dayKey('2026-11-03T06:00:00Z', 'UTC')).toBe('2026-11-03');
  });
});
