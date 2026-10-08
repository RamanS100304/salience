import { describe, expect, it } from 'vitest';

import { isPlausibleZone, resolveReaderZone } from './time-zone';

describe('isPlausibleZone', () => {
  it.each(['Asia/Kolkata', 'Asia/Calcutta', 'UTC', 'America/Argentina/Buenos_Aires', 'Etc/GMT+5'])(
    'lets %s through to the API, which decides',
    (zone) => {
      expect(isPlausibleZone(zone)).toBe(true);
    },
  );
  it.each(['', 'Asia/Kolkata; path=/', '../etc', 'a'.repeat(65), '<script>', null])(
    'keeps %s out of a URL',
    (zone) => {
      expect(isPlausibleZone(zone)).toBe(false);
    },
  );
});

describe('resolveReaderZone', () => {
  it('prefers the browser’s cookie, then the account, then UTC', () => {
    expect(resolveReaderZone('Asia/Kolkata', 'Europe/London')).toBe('Asia/Kolkata');
    expect(resolveReaderZone(undefined, 'Europe/London')).toBe('Europe/London');
    expect(resolveReaderZone(null, null)).toBe('UTC');
  });

  it('ignores a cookie that is not shaped like a zone', () => {
    expect(resolveReaderZone('"><script>', 'Europe/London')).toBe('Europe/London');
  });
});
