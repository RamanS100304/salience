import { NextResponse, type NextRequest } from 'next/server';

import { API_V1 } from '@/lib/api/endpoints';
import { renewSession } from '@/lib/auth/renew';
import {
  ACCESS_COOKIE,
  REFRESH_COOKIE,
  buildSessionCookies,
  clearedSessionCookies,
} from '@/lib/auth/session';
import { REQUEST_ID_HEADER } from '@/lib/constants';
import { clientEnv, serverEnv } from '@/lib/env';

/**
 * The authenticated passthrough (§3.3).
 *
 * Server Components reach the API through `lib/api/server.ts`. Client
 * components cannot: the access token lives in an httpOnly cookie precisely so
 * that JavaScript cannot read it (ADR-002), which means a browser `fetch` has
 * nothing to put in an Authorization header. This route is the missing half —
 * the browser calls a same-origin URL, the cookie rides along automatically,
 * and this handler attaches the bearer token server-side.
 *
 * It is deliberately generic rather than one route per endpoint. The alternative
 * is a hand-written passthrough per resource, which is a file that gets
 * forgotten every time a module lands and a place for the auth handling to
 * drift between copies.
 *
 * ## What it will and will not forward
 *
 * The path must resolve under `/api/v1`. Anything else — `/docs`, `/openapi.json`,
 * a traversal attempt — is refused here rather than handed to the API, because
 * a proxy that forwards whatever it is given is an open relay onto the API's
 * whole surface with a real user's credential attached.
 *
 * Only three request headers cross. In particular the browser's own
 * `Authorization` and `Cookie` headers are dropped: the credential is taken from
 * the cookie jar by this handler, and a client that supplied its own would be
 * trying to act as someone else.
 *
 * ## Renewal
 *
 * `middleware.ts` does not run on this path (see its matcher), so renewal here
 * is this handler's job and nobody else's. A 401 from the API is retried once
 * with a freshly rotated pair, and the new cookies ride back on the response —
 * a route handler can write cookies, which is the whole reason renewal can live
 * here at all. Concurrent calls that all need a renewal share one exchange
 * (`lib/auth/renew.ts`); presenting the same refresh token twice would look like
 * a stolen token and revoke the family.
 *
 * If renewal fails the session is genuinely gone, so the cookies are cleared and
 * the 401 is passed through for the client to act on.
 */

export const dynamic = 'force-dynamic';

/** Everything else the browser sends is dropped rather than relayed. */
const FORWARDED_REQUEST_HEADERS = ['accept', 'content-type', 'idempotency-key'] as const;

/**
 * Enough for the client to parse a Problem Details body and quote a request id,
 * and, for a download (M7), the name the file is offered under.
 */
const FORWARDED_RESPONSE_HEADERS = [
  'content-type',
  'content-disposition',
  'server-timing',
  REQUEST_ID_HEADER,
] as const;

const METHODS_WITH_BODY = new Set(['POST', 'PUT', 'PATCH']);

/**
 * The ceiling on one upstream attempt. A 401 costs a second attempt after the
 * renewal, so a request can legitimately take up to twice this — which is why
 * `lib/api/client.ts` allows for two of them before giving up on the proxy.
 */
const TIMEOUT_MS = clientEnv.NEXT_PUBLIC_API_TIMEOUT_MS;

interface RouteContext {
  params: Promise<{ path: string[] }>;
}

/**
 * Resolve the captured segments to an API path, or `null` if they are not one.
 *
 * `decodeURIComponent` has already been applied by the router, so a segment
 * containing `/` or `..` here is an attempt to escape the prefix rather than a
 * legitimate identifier — none of this API's path parameters are anything but
 * UUIDs and fixed words.
 */
function resolveApiPath(segments: string[]): string | null {
  if (segments.length === 0) return null;
  if (segments.some((segment) => segment === '' || segment.includes('/') || segment === '..')) {
    return null;
  }

  const path = `/${segments.join('/')}`;
  return path === API_V1 || path.startsWith(`${API_V1}/`) ? path : null;
}

function buildUpstreamHeaders(request: NextRequest, accessToken: string | null): Headers {
  const headers = new Headers();

  for (const name of FORWARDED_REQUEST_HEADERS) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  if (!headers.has('accept')) headers.set('accept', 'application/json');

  if (accessToken) headers.set('Authorization', `Bearer ${accessToken}`);

  // Attribute the audit row and the session list to the person at the keyboard,
  // not to the Node process relaying for them.
  const userAgent = request.headers.get('user-agent');
  if (userAgent) headers.set('User-Agent', userAgent);

  const clientIp = request.headers.get('x-forwarded-for') ?? request.headers.get('x-real-ip');
  if (clientIp) headers.set('X-Forwarded-For', clientIp);

  return headers;
}

async function callApi(
  request: NextRequest,
  url: string,
  body: ArrayBuffer | undefined,
  accessToken: string | null,
): Promise<Response> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), TIMEOUT_MS);

  try {
    return await fetch(url, {
      method: request.method,
      headers: buildUpstreamHeaders(request, accessToken),
      body,
      cache: 'no-store',
      signal: controller.signal,
    });
  } finally {
    clearTimeout(timeout);
  }
}

function problem(status: number, code: string, title: string, detail: string): NextResponse {
  // The same RFC 9457 shape the API produces, so `ApiError` parses a failure
  // raised by the proxy exactly as it parses one raised by the API.
  return NextResponse.json(
    {
      type: `https://api.salience.app/errors/${code.toLowerCase().replaceAll('_', '-')}`,
      title,
      status,
      detail,
      code,
      request_id: null,
      errors: [],
    },
    { status },
  );
}

async function handler(request: NextRequest, context: RouteContext): Promise<NextResponse> {
  const { path } = await context.params;
  const apiPath = resolveApiPath(path);

  if (!apiPath) {
    return problem(
      404,
      'PROXY_PATH_NOT_ALLOWED',
      'Not found',
      'That path is not reachable through the application proxy.',
    );
  }

  const { API_INTERNAL_URL } = serverEnv();
  const url = `${API_INTERNAL_URL}${apiPath}${request.nextUrl.search}`;

  // Read once, up front: the body has to survive being sent a second time if
  // the first attempt comes back 401 and the session is renewed.
  const body = METHODS_WITH_BODY.has(request.method) ? await request.arrayBuffer() : undefined;

  const accessToken = request.cookies.get(ACCESS_COOKIE)?.value ?? null;
  const refreshToken = request.cookies.get(REFRESH_COOKIE)?.value ?? null;

  let upstream: Response;
  try {
    upstream = await callApi(request, url, body, accessToken);
  } catch (cause) {
    const aborted = cause instanceof Error && cause.name === 'AbortError';
    return problem(
      504,
      aborted ? 'API_TIMEOUT' : 'API_UNREACHABLE',
      aborted ? 'Upstream timed out' : 'Upstream unavailable',
      aborted
        ? `The API did not respond within ${TIMEOUT_MS}ms.`
        : 'The API could not be reached. Check that the backend is running.',
    );
  }

  let renewed: ReturnType<typeof buildSessionCookies> | null = null;
  let signedOut = false;

  if (upstream.status === 401 && refreshToken) {
    const renewal = await renewSession(refreshToken, {
      userAgent: request.headers.get('user-agent'),
      forwardedFor: request.headers.get('x-forwarded-for'),
    });

    if (renewal.outcome === 'unavailable') {
      // Not a refusal: keep the session, and do not relay the 401, which the
      // browser would take as signed out (ADR-084).
      return problem(
        503,
        'API_UNREACHABLE',
        'Upstream unavailable',
        'Your session could not be renewed just now. Please retry shortly.',
      );
    }

    if (renewal.outcome === 'renewed') {
      renewed = buildSessionCookies(renewal.tokens);
      try {
        upstream = await callApi(request, url, body, renewal.tokens.access_token);
      } catch {
        return problem(
          504,
          'API_UNREACHABLE',
          'Upstream unavailable',
          'The API could not be reached after renewing the session.',
        );
      }
    } else {
      // Revoked, expired, or flagged for reuse. Nothing to retry with.
      signedOut = true;
    }
  }

  const headers = new Headers();
  for (const name of FORWARDED_RESPONSE_HEADERS) {
    const value = upstream.headers.get(name);
    if (value) headers.set(name, value);
  }
  // A relayed API response is per-user and never cacheable by an intermediary.
  headers.set('Cache-Control', 'no-store');

  const response =
    upstream.status === 204
      ? new NextResponse(null, { status: 204, headers })
      : new NextResponse(await upstream.arrayBuffer(), { status: upstream.status, headers });

  for (const cookie of renewed ?? (signedOut ? clearedSessionCookies() : [])) {
    response.cookies.set(cookie.name, cookie.value, cookie.options);
  }

  return response;
}

export const GET = handler;
export const POST = handler;
export const PATCH = handler;
export const PUT = handler;
export const DELETE = handler;
