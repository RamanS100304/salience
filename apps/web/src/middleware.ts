import { NextResponse, type NextRequest } from 'next/server';

import type { TokenPair } from '@salience/contracts';

import {
  ACCESS_COOKIE,
  REFRESH_COOKIE,
  buildSessionCookies,
  clearedSessionCookies,
} from '@/lib/auth/session';

/**
 * Route protection and transparent token renewal.
 *
 * Renewal happens here rather than in the data layer for a structural reason: a
 * React Server Component cannot write a cookie, so by the time an RSC discovers
 * its access token has expired it is too late to do anything about it. Middleware
 * runs before the render, can write cookies onto the response, and can rewrite
 * the request headers the render then reads — so a renewal is invisible to every
 * page and to the user.
 *
 * The trigger is the access cookie's own absence. Its `maxAge` matches the
 * token's lifetime, so the browser drops it exactly when it stops being useful.
 * That means nothing outside the API ever decodes or verifies a JWT, which keeps
 * the signing key out of the edge runtime entirely.
 */

/**
 * Everything under these prefixes requires a session.
 *
 * Kept in step with the application shell: every route rendered inside
 * `app/(app)` belongs here. The API enforces the same rules independently —
 * this list only decides whether to render a page or send someone to sign in.
 */
const PROTECTED_PREFIXES = [
  '/dashboard',
  '/persons',
  '/analytics',
  '/reports',
  '/settings',
  '/account',
] as const;

/** Signed-in users are bounced away from these. */
const AUTH_PREFIXES = ['/login', '/signup', '/forgot-password', '/reset-password'] as const;

const SIGNED_IN_LANDING = '/dashboard';

function matches(pathname: string, prefixes: readonly string[]): boolean {
  return prefixes.some((prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`));
}

async function renew(request: NextRequest, refreshToken: string): Promise<TokenPair | null> {
  const apiUrl = process.env.API_INTERNAL_URL;
  if (!apiUrl) return null;

  try {
    const response = await fetch(`${apiUrl}/api/v1/auth/refresh`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        // Forwarded so the API records the real client on the rotated session
        // rather than attributing every renewal to the edge runtime.
        'X-Forwarded-For': request.headers.get('X-Forwarded-For') ?? '',
        'User-Agent': request.headers.get('User-Agent') ?? '',
      },
      body: JSON.stringify({ refresh_token: refreshToken }),
      cache: 'no-store',
    });
    if (!response.ok) return null;
    return (await response.json()) as TokenPair;
  } catch {
    // The API being unreachable is not a reason to destroy a valid session.
    return null;
  }
}

function redirectToLogin(request: NextRequest): NextResponse {
  const url = new URL('/login', request.url);
  const target = request.nextUrl.pathname + request.nextUrl.search;
  if (target !== '/') url.searchParams.set('next', target);

  const response = NextResponse.redirect(url);
  for (const cookie of clearedSessionCookies()) {
    response.cookies.set(cookie.name, cookie.value, cookie.options);
  }
  return response;
}

export async function middleware(request: NextRequest): Promise<NextResponse> {
  const { pathname } = request.nextUrl;
  const accessToken = request.cookies.get(ACCESS_COOKIE)?.value;
  const refreshToken = request.cookies.get(REFRESH_COOKIE)?.value;

  const isProtected = matches(pathname, PROTECTED_PREFIXES);
  const isAuthPage = matches(pathname, AUTH_PREFIXES);

  // Already signed in and heading for the sign-in page: send them onward.
  if (isAuthPage && accessToken) {
    return NextResponse.redirect(new URL(SIGNED_IN_LANDING, request.url));
  }

  if (accessToken) {
    return NextResponse.next();
  }

  if (!refreshToken) {
    return isProtected ? redirectToLogin(request) : NextResponse.next();
  }

  // No access token but a refresh token survives: renew before rendering.
  const tokens = await renew(request, refreshToken);

  if (!tokens) {
    // The family was revoked, expired, or flagged for reuse. Sign out.
    if (isAuthPage) {
      const response = NextResponse.next();
      for (const cookie of clearedSessionCookies()) {
        response.cookies.set(cookie.name, cookie.value, cookie.options);
      }
      return response;
    }
    return isProtected ? redirectToLogin(request) : NextResponse.next();
  }

  if (isAuthPage) {
    const response = NextResponse.redirect(new URL(SIGNED_IN_LANDING, request.url));
    for (const cookie of buildSessionCookies(tokens)) {
      response.cookies.set(cookie.name, cookie.value, cookie.options);
    }
    return response;
  }

  // Rewrite the Cookie header the render will read, so the new access token is
  // visible in this same request rather than only on the next one.
  const forwardedCookies = request.cookies
    .getAll()
    .filter((cookie) => cookie.name !== ACCESS_COOKIE && cookie.name !== REFRESH_COOKIE)
    .map((cookie) => `${cookie.name}=${cookie.value}`);
  forwardedCookies.push(`${ACCESS_COOKIE}=${tokens.access_token}`);
  forwardedCookies.push(`${REFRESH_COOKIE}=${tokens.refresh_token}`);

  const headers = new Headers(request.headers);
  headers.set('cookie', forwardedCookies.join('; '));

  const response = NextResponse.next({ request: { headers } });
  for (const cookie of buildSessionCookies(tokens)) {
    response.cookies.set(cookie.name, cookie.value, cookie.options);
  }
  return response;
}

export const config = {
  // Everything except static assets and the Next.js internals. Renewal must not
  // be attempted for an image request.
  matcher: ['/((?!_next/static|_next/image|favicon.ico|icon.svg|.*\\.(?:png|jpg|svg|webp)$).*)'],
};
