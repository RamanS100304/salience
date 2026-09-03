/**
 * Where the sidebar's collapsed state lives.
 *
 * In a cookie, not in `localStorage`, and read on the server before the shell
 * renders. That choice is the whole reason the sidebar does not flicker.
 *
 * `localStorage` is only readable after hydration, so a persisted "collapsed"
 * preference can only ever be applied *after* the browser has already painted
 * the expanded sidebar — the layout visibly jumps on every page load. A cookie
 * arrives with the request, so the server renders the correct width the first
 * time and there is nothing to correct.
 *
 * This module is imported by both halves of the application: the layout parses
 * the incoming cookie, and the store writes it back on toggle. It therefore
 * must not import `server-only`, and must not assume `document` exists.
 */

export const SIDEBAR_COOKIE = 'salience_sidebar';

/** A preference, not a session: a year is the right order of magnitude. */
export const SIDEBAR_COOKIE_MAX_AGE = 60 * 60 * 24 * 365;

const COLLAPSED = 'collapsed';
const EXPANDED = 'expanded';

/**
 * Interpret the cookie value.
 *
 * Anything unrecognised — absent, corrupted, or written by an older build —
 * means expanded, because an expanded sidebar is the state in which every
 * navigation item is legible.
 */
export function parseSidebarCookie(value: string | undefined | null): boolean {
  return value === COLLAPSED;
}

export function serializeSidebarState(collapsed: boolean): string {
  return collapsed ? COLLAPSED : EXPANDED;
}

/**
 * Persist the preference from the browser.
 *
 * Not httpOnly and not a credential: it is a display preference, and the server
 * reads it purely to choose a CSS class. `SameSite=Lax` keeps it off cross-site
 * requests anyway.
 */
export function writeSidebarCookie(collapsed: boolean): void {
  if (typeof document === 'undefined') return;
  document.cookie =
    `${SIDEBAR_COOKIE}=${serializeSidebarState(collapsed)}; ` +
    `path=/; max-age=${SIDEBAR_COOKIE_MAX_AGE}; samesite=lax`;
}
