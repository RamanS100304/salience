import { describe, expect, it } from 'vitest';

import { isPlausibleZone } from './time-zone';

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
