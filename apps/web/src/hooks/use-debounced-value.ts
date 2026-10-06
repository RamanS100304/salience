'use client';

import { useEffect, useState } from 'react';

/**
 * A value that follows `value` after it has been still for `delayMs`.
 *
 * For a search box that asks the server: typing "urgent" should be one request
 * for "urgent", not six for each prefix. The raw value still drives the input, so
 * typing never lags; only the query key waits.
 */
export function useDebouncedValue<T>(value: T, delayMs = 250): T {
  const [debounced, setDebounced] = useState(value);

  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(value), delayMs);
    return () => window.clearTimeout(timer);
  }, [value, delayMs]);

  return debounced;
}
