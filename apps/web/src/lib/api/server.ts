import 'server-only';

import { headers } from 'next/headers';

import { getAccessToken } from '@/lib/auth/session';
import { REQUEST_ID_HEADER } from '@/lib/constants';
import { clientEnv, serverEnv } from '@/lib/env';

import { ApiError, apiErrorFromResponse } from './problem';

/**
 * The server-side API client.
 *
 * Every call from a Server Component or a Server Action goes through here. The
 * browser never talks to FastAPI directly (ADR-002) — it talks to this app,
 * which holds the credential and forwards it server-to-server.
 *
 * The inbound request id is propagated so a log line in FastAPI can be tied back
 * to the page render that caused it.
 *
 * The access token is read from the httpOnly cookie and attached as a bearer
 * header, so callers never handle a credential. Renewal is not done here:
 * a React Server Component cannot write a cookie, so `middleware.ts` refreshes
 * before the render begins (see the comment there).
 */

export interface ServerFetchOptions extends RequestInit {
  /**
   * Serialised as JSON with the appropriate content type. Takes precedence over
   * `body`, which stays available for the multipart and streaming cases.
   */
  json?: unknown;
  /** Abort the request after this many milliseconds. */
  timeoutMs?: number;
  /**
   * Skip the session cookie. Used by the sign-in and password-reset calls,
   * which are unauthenticated by definition and must not carry a stale token.
   */
  anonymous?: boolean;
  /**
   * Non-2xx statuses to treat as success and parse normally.
   *
   * Some endpoints answer with a full domain body under an error status — the
   * readiness probe returns 503 with the complete list of failing checks. That
   * body is information, and throwing it away to raise a generic "request
   * failed" is strictly worse than reading it.
   */
  acceptStatuses?: readonly number[];
}

/**
 * One knob, three consumers — see `NEXT_PUBLIC_API_TIMEOUT_MS` in `lib/env.ts`.
 * A caller may still override it per request where it knows better.
 */
const DEFAULT_TIMEOUT_MS = clientEnv.NEXT_PUBLIC_API_TIMEOUT_MS;

export async function serverFetch<T>(path: string, options: ServerFetchOptions = {}): Promise<T> {
  const {
    json,
    timeoutMs = DEFAULT_TIMEOUT_MS,
    headers: extraHeaders,
    body,
    acceptStatuses = [],
    anonymous = false,
    ...init
  } = options;
  const { API_INTERNAL_URL } = serverEnv();

  const requestHeaders = new Headers(extraHeaders);
  requestHeaders.set('Accept', 'application/json');

  if (json !== undefined) {
    requestHeaders.set('Content-Type', 'application/json');
  }

  if (!anonymous && !requestHeaders.has('Authorization')) {
    const accessToken = await getAccessToken();
    if (accessToken) {
      requestHeaders.set('Authorization', `Bearer ${accessToken}`);
    }
  }

  const inbound = await headers();

  // Continue the trace the BFF was handed, rather than starting a new one.
  const inboundRequestId = inbound.get(REQUEST_ID_HEADER);
  if (inboundRequestId) {
    requestHeaders.set(REQUEST_ID_HEADER, inboundRequestId);
  }

  // Forward who the browser actually is. Without this the API sees the Node
  // process making the call, and every session and audit row records the BFF
  // instead of the user — which turns "recognise your own devices" into a list
  // of identical entries reading "node".
  const userAgent = inbound.get('user-agent');
  if (userAgent) {
    requestHeaders.set('User-Agent', userAgent);
  }

  const clientIp = inbound.get('x-forwarded-for') ?? inbound.get('x-real-ip');
  if (clientIp) {
    requestHeaders.set('X-Forwarded-For', clientIp);
  }

  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), timeoutMs);

  let response: Response;
  try {
    response = await fetch(`${API_INTERNAL_URL}${path}`, {
      ...init,
      headers: requestHeaders,
      body: json === undefined ? body : JSON.stringify(json),
      signal: controller.signal,
    });
  } catch (cause) {
    const aborted = cause instanceof Error && cause.name === 'AbortError';
    throw new ApiError(
      aborted
        ? `The API did not respond within ${timeoutMs}ms.`
        : 'Could not reach the API. Is the backend running on ' + API_INTERNAL_URL + '?',
      { status: 0, code: aborted ? 'API_TIMEOUT' : 'API_UNREACHABLE', cause },
    );
  } finally {
    clearTimeout(timeout);
  }

  if (!response.ok && !acceptStatuses.includes(response.status)) {
    throw await apiErrorFromResponse(response);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}
