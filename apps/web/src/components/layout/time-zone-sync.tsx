'use client';

import { useRouter } from 'next/navigation';
import { useEffect } from 'react';

import { browserTimeZone, readTimeZoneCookie, writeTimeZoneCookie } from '@/lib/time-zone';

/**
 * Tells the server which zone this browser is in (ADR-055).
 *
 * Mounted once in the authenticated shell. When the browser's zone differs from
 * the cookie — the first visit on a device, or after travelling — it writes the
 * cookie and refreshes the page once, so anything drawn in days is redrawn in
 * the reader's own. When they already agree it does nothing, which is every
 * page after the first.
 *
 * Renders nothing.
 */
export function TimeZoneSync() {
  const router = useRouter();

  useEffect(() => {
    const zone = browserTimeZone();
    if (!zone || readTimeZoneCookie() === zone) return;
    writeTimeZoneCookie(zone);
    router.refresh();
  }, [router]);

  return null;
}
