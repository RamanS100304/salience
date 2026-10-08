/**
 * The reader's time zone, carried from the browser to the server (ADR-055).
 *
 * Analytics draw every day, week and month boundary in the reader's zone. A
 * Server Component cannot ask the browser for it, so the app writes the zone
 * the browser reports (`Intl.DateTimeFormat().resolvedOptions().timeZone`) into
 * a small cookie, and the analytics pages read it and pass it to the API as
 * `tz`. Before the cookie exists — the first page after signing in on a new
 * device — the account's own settings zone applies.
 *
 * This module is imported by both halves of the app, so it must not import
 * `server-only`, and must not assume `document` exists.
 *
 * It is not a credential and is readable by script on purpose: the browser is
 * the authority for it. The API validates it like any other input and answers
 * a legacy alias (`Asia/Calcutta`, which Chrome on Windows sends) with the
 * canonical zone.
 */

export const TIME_ZONE_COOKIE = 'salience_tz';

/** A year: a zone changes when a person moves, not between visits. */
export const TIME_ZONE_COOKIE_MAX_AGE = 60 * 60 * 24 * 365;

/**
 * The shape of an IANA zone name, checked before it is sent anywhere.
 *
 * Deliberately loose: the API knows which zones exist, and it refuses an
 * unknown one with a 422. This only keeps a cookie someone has tampered with
 * from carrying arbitrary text into a URL.
 */
const ZONE_SHAPE = /^[A-Za-z][A-Za-z0-9_+-]*(\/[A-Za-z0-9_+-]+){0,2}$/;

export function isPlausibleZone(value: string | null | undefined): value is string {
  return typeof value === 'string' && value.length <= 64 && ZONE_SHAPE.test(value);
}

/** The zone this browser reports, or null if it reports none we would send. */
export function browserTimeZone(): string | null {
  try {
    const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
    return isPlausibleZone(zone) ? zone : null;
  } catch {
    return null;
  }
}

/** The cookie's current value in this browser, if any. */
export function readTimeZoneCookie(): string | null {
  if (typeof document === 'undefined') return null;
  const prefix = `${TIME_ZONE_COOKIE}=`;
  const entry = document.cookie.split('; ').find((part) => part.startsWith(prefix));
  return entry ? decodeURIComponent(entry.slice(prefix.length)) : null;
}

/** Same attributes as the sidebar preference: a preference, not a credential. */
export function writeTimeZoneCookie(zone: string): void {
  if (typeof document === 'undefined') return;
  document.cookie =
    `${TIME_ZONE_COOKIE}=${encodeURIComponent(zone)}; Path=/; ` +
    `Max-Age=${TIME_ZONE_COOKIE_MAX_AGE}; SameSite=Lax`;
}

/**
 * The zone every timestamp on a page is drawn in.
 *
 * The cookie when the browser has written one, else the account's settings
 * zone, else UTC. Resolved once on the server and handed to the client
 * (`ReaderTimeZoneProvider`), so a server-rendered time and a client-rendered
 * one are always the same text: before this, client components formatted in
 * the browser's zone and server ones in the server's, so the workspace said a
 * conversation started at 17:10 above a first message sent at 22:40, and React
 * reported a hydration mismatch on every page that showed a time (M6 review;
 * the M5b record had deferred it to M10).
 */
export function resolveReaderZone(
  cookieValue: string | null | undefined,
  accountZone: string | null | undefined,
): string {
  if (isPlausibleZone(cookieValue)) return cookieValue;
  if (isPlausibleZone(accountZone)) return accountZone;
  return 'UTC';
}
