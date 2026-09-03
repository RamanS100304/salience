import 'server-only';

import { cookies } from 'next/headers';

import type { TokenPair } from '@salience/contracts';

/**
 * The cookie boundary (ADR-002).
 *
 * Tokens live in httpOnly cookies written by this application's server. The
 * browser never holds a bearer token in JavaScript, so a cross-site scripting
 * bug cannot exfiltrate a session — and because the cookie is readable on the
 * server, React Server Components can render authenticated pages without a
 * client-side fetch waterfall.
 *
 * Two cookies rather than one, with different lifetimes and SameSite policies:
 *
 * * **access** — short-lived, `SameSite=Lax` so that following a link into the
 *   app from elsewhere still renders as signed in.
 * * **refresh** — long-lived, `SameSite=Strict`, and never sent on a cross-site
 *   navigation.
 *
 * The access cookie's `maxAge` matches the token's own expiry, which makes the
 * cookie's absence the signal that a refresh is due. `middleware.ts` acts on
 * that, so nothing has to decode a JWT outside the API.
 */

export const ACCESS_COOKIE = 'salience_access';
export const REFRESH_COOKIE = 'salience_refresh';

/** Seconds of slack, so a token is replaced slightly before it actually expires. */
const EXPIRY_SKEW_SECONDS = 15;

const isProduction = process.env.NODE_ENV === 'production';

export interface SessionCookie {
  name: string;
  value: string;
  options: {
    httpOnly: true;
    secure: boolean;
    sameSite: 'lax' | 'strict';
    path: string;
    maxAge: number;
  };
}

/**
 * Build the two cookies for a freshly issued token pair.
 *
 * Returned rather than written, because the caller decides where they belong —
 * a Server Action writes them through `cookies()`, middleware writes them onto
 * a `NextResponse`, and neither can use the other's API.
 */
export function buildSessionCookies(
  tokens: TokenPair,
  { rememberMe = false }: { rememberMe?: boolean } = {},
): SessionCookie[] {
  const refreshMaxAge = rememberMe ? 60 * 60 * 24 * 30 : 60 * 60 * 24 * 7;

  return [
    {
      name: ACCESS_COOKIE,
      value: tokens.access_token,
      options: {
        httpOnly: true,
        secure: isProduction,
        sameSite: 'lax',
        path: '/',
        maxAge: Math.max(tokens.expires_in - EXPIRY_SKEW_SECONDS, 30),
      },
    },
    {
      name: REFRESH_COOKIE,
      value: tokens.refresh_token,
      options: {
        httpOnly: true,
        secure: isProduction,
        sameSite: 'strict',
        path: '/',
        maxAge: refreshMaxAge,
      },
    },
  ];
}

/** Cookie shapes that clear the session, for use on sign-out and on failure. */
export function clearedSessionCookies(): SessionCookie[] {
  return [ACCESS_COOKIE, REFRESH_COOKIE].map((name) => ({
    name,
    value: '',
    options: {
      httpOnly: true as const,
      secure: isProduction,
      sameSite: 'lax' as const,
      path: '/',
      maxAge: 0,
    },
  }));
}

/** Write a token pair into the response, from a Server Action or Route Handler. */
export async function writeSession(
  tokens: TokenPair,
  options: { rememberMe?: boolean } = {},
): Promise<void> {
  const store = await cookies();
  for (const cookie of buildSessionCookies(tokens, options)) {
    store.set(cookie.name, cookie.value, cookie.options);
  }
}

export async function clearSession(): Promise<void> {
  const store = await cookies();
  for (const cookie of clearedSessionCookies()) {
    store.set(cookie.name, cookie.value, cookie.options);
  }
}

export async function getAccessToken(): Promise<string | null> {
  return (await cookies()).get(ACCESS_COOKIE)?.value ?? null;
}

export async function getRefreshToken(): Promise<string | null> {
  return (await cookies()).get(REFRESH_COOKIE)?.value ?? null;
}

/** Whether the caller presents anything that could be a session. */
export async function hasSession(): Promise<boolean> {
  const store = await cookies();
  return store.has(ACCESS_COOKIE) || store.has(REFRESH_COOKIE);
}
