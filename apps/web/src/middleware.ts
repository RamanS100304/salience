import { NextResponse, type NextRequest } from 'next/server';

import { renewSession } from '@/lib/auth/renew';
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
 *
 * **This runs for page and RSC requests only.** `/api/proxy` is excluded from
 * the matcher below, because the BFF proxy renews for itself. Two layers both
 * renewing the same request would present the same refresh token twice, and the
 * API — correctly — treats a replayed refresh token as a stolen one and revokes
 * the family. One owner per class of request; see `lib/auth/renew.ts`.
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
  '/search',
  '/settings',
  '/account',
] as const;

/** Signed-in users are bounced away from these. */
const AUTH_PREFIXES = ['/login', '/signup', '/forgot-password', '/reset-password'] as const;

const SIGNED_IN_LANDING = '/dashboard';

function matches(pathname: string, prefixes: readonly string[]): boolean {
  return prefixes.some((prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`));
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
  const renewal = await renewSession(refreshToken, {
    userAgent: request.headers.get('User-Agent'),
    forwardedFor: request.headers.get('X-Forwarded-For'),
  });

  if (renewal.outcome === 'unavailable') {
    // The API could not answer, which says nothing about the session (ADR-084).
    // Keep both cookies and render: the page shows its error, and the next
    // request tries again.
    return NextResponse.next();
  }

  if (renewal.outcome === 'refused') {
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

  const { tokens } = renewal;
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
  // Everything except static assets, the Next.js internals, and the BFF proxy.
  //
  // Renewal must not be attempted for an image request, and must not be
  // attempted for `/api/proxy` at all: that route owns renewal for the requests
  // it forwards, and a second renewal here would race it into a false reuse
  // detection.
  matcher: [
    '/((?!api/proxy|_next/static|_next/image|favicon.ico|icon.svg|.*\\.(?:png|jpg|svg|webp)$).*)',
  ],
};
