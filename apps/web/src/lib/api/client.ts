import { clientEnv } from '@/lib/env';

import { filenameFromDisposition } from './disposition';
import { ApiError, apiErrorFromResponse } from './problem';

/**
 * The client-side API client.
 *
 * Every browser request in the product goes through here, and every one of them
 * is same-origin. The browser has no bearer token to send — that is the point of
 * ADR-002 — so it calls `/api/proxy/…`, the httpOnly cookie rides along, and the
 * route handler attaches the credential server-side.
 *
 * The counterpart is `lib/api/server.ts`, which does the same job for Server
 * Components and Server Actions. Two clients rather than one because they solve
 * different problems: the server one reads a cookie jar it has direct access to,
 * this one cannot see a cookie at all.
 *
 * ## When to use this rather than a Server Action
 *
 * Server Actions are the default for mutations, and they end in
 * `revalidatePath` so the server stays the source of truth (§8.1). This client
 * exists for the surfaces where that model is the wrong one: the transcript is
 * cursor-paginated and appended to optimistically, and revalidating its route
 * would discard every loaded slice and the user's scroll position in order to
 * re-fetch data the client already had. Those surfaces own a React Query cache
 * and mutate through here.
 */

/** Everything here is relative to the BFF passthrough, never to the API host. */
export const PROXY_PREFIX = '/api/proxy';

/**
 * The browser waits for the proxy, and the proxy may make two upstream attempts
 * — one that answers 401, and the retry after renewal. Bounding the browser at
 * the same number as a single attempt would make the caller give up on a
 * request that was still legitimately in progress, and report a timeout for
 * what was actually a successful renewal.
 */
const DEFAULT_TIMEOUT_MS = 2 * clientEnv.NEXT_PUBLIC_API_TIMEOUT_MS + 1_000;

export interface ClientFetchOptions extends Omit<RequestInit, 'body'> {
  /** Serialised as JSON with the appropriate content type. */
  json?: unknown;
  body?: BodyInit | null;
  /**
   * Retry token for an idempotent create.
   *
   * Generate one per user intent, not per attempt — see `lib/api/idempotency`.
   */
  idempotencyKey?: string;
  timeoutMs?: number;
}

export interface ClientResponse<T> {
  data: T;
  /**
   * The upstream status.
   *
   * Exposed because it carries meaning on one endpoint that matters: appending
   * a message answers 201 when it created the turn and **200 when the
   * idempotency key was replayed** and nothing was created. An optimistic list
   * needs that distinction to know whether to keep its placeholder row or drop
   * it (ADR-027).
   */
  status: number;
}

/**
 * A signal that fires when the caller's signal fires, or when time runs out.
 *
 * Written by hand rather than with `AbortSignal.any`, which is recent enough
 * that a browser in a university lab may not have it — and a data layer that
 * throws `AbortSignal.any is not a function` on first use is a worse failure
 * than the timeout it was added to implement.
 */
function withTimeout(signal: AbortSignal | null | undefined, timeoutMs: number) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(new Error('timeout')), timeoutMs);

  function abort() {
    controller.abort(signal?.reason);
  }

  if (signal) {
    if (signal.aborted) abort();
    else signal.addEventListener('abort', abort, { once: true });
  }

  return {
    signal: controller.signal,
    cleanup() {
      clearTimeout(timeout);
      signal?.removeEventListener('abort', abort);
    },
    timedOut: () => controller.signal.aborted && !signal?.aborted,
  };
}

/**
 * Sign the user out once, no matter how many requests discovered it at once.
 *
 * A terminal 401 means the proxy already tried to renew and could not, so the
 * session is gone and every in-flight request is about to fail the same way.
 * Without the latch, four parallel queries would each start a navigation.
 */
let redirectingToLogin = false;

function handleTerminalUnauthorized(): void {
  if (typeof window === 'undefined' || redirectingToLogin) return;
  redirectingToLogin = true;

  const target = window.location.pathname + window.location.search;
  const next = target && target !== '/' ? `?next=${encodeURIComponent(target)}` : '';
  window.location.assign(`/login${next}`);
}

/** Perform a request and return the parsed body alongside its status. */
export async function clientRequest<T>(
  path: string,
  options: ClientFetchOptions = {},
): Promise<ClientResponse<T>> {
  const {
    json,
    body,
    idempotencyKey,
    timeoutMs = DEFAULT_TIMEOUT_MS,
    headers: extraHeaders,
    signal,
    ...init
  } = options;

  const headers = new Headers(extraHeaders);
  headers.set('Accept', 'application/json');
  if (json !== undefined) headers.set('Content-Type', 'application/json');
  if (idempotencyKey) headers.set('Idempotency-Key', idempotencyKey);

  const abort = withTimeout(signal, timeoutMs);

  let response: Response;
  try {
    response = await fetch(`${PROXY_PREFIX}${path}`, {
      ...init,
      headers,
      body: json === undefined ? body : JSON.stringify(json),
      signal: abort.signal,
      credentials: 'same-origin',
    });
  } catch (cause) {
    const timedOut = abort.timedOut();
    // A cancelled query is not a failure to report — React Query discards it.
    if (!timedOut && signal?.aborted) throw cause;

    throw new ApiError(
      timedOut
        ? `The request did not complete within ${timeoutMs}ms.`
        : 'Could not reach the application server.',
      { status: 0, code: timedOut ? 'API_TIMEOUT' : 'API_UNREACHABLE', cause },
    );
  } finally {
    abort.cleanup();
  }

  if (!response.ok) {
    const error = await apiErrorFromResponse(response);
    if (error.isUnauthorized) handleTerminalUnauthorized();
    throw error;
  }

  if (response.status === 204) {
    return { data: undefined as T, status: 204 };
  }

  return { data: (await response.json()) as T, status: response.status };
}

/** Perform a request and return only its body. */
export async function clientFetch<T>(path: string, options: ClientFetchOptions = {}): Promise<T> {
  return (await clientRequest<T>(path, options)).data;
}

export interface DownloadedFile {
  blob: Blob;
  filename: string | null;
}

/**
 * Fetch a file through the proxy, failing exactly as `clientRequest` does.
 *
 * A plain link would navigate to the file, and a refusal — a report that was
 * withdrawn, or is not ready — would then replace the page with a JSON body.
 * Fetching it instead keeps the reader where they are and turns a refusal into
 * an `ApiError` the caller can say something useful about.
 */
export async function clientDownload(
  path: string,
  options: Pick<ClientFetchOptions, 'signal' | 'timeoutMs'> = {},
): Promise<DownloadedFile> {
  const { signal, timeoutMs = DEFAULT_TIMEOUT_MS } = options;
  const abort = withTimeout(signal, timeoutMs);

  let response: Response;
  try {
    response = await fetch(`${PROXY_PREFIX}${path}`, {
      headers: { Accept: 'application/pdf, application/problem+json' },
      signal: abort.signal,
      credentials: 'same-origin',
    });
    if (!response.ok) {
      const error = await apiErrorFromResponse(response);
      if (error.isUnauthorized) handleTerminalUnauthorized();
      throw error;
    }
    return {
      blob: await response.blob(),
      filename: filenameFromDisposition(response.headers.get('content-disposition')),
    };
  } catch (cause) {
    if (cause instanceof ApiError) throw cause;
    const timedOut = abort.timedOut();
    if (!timedOut && signal?.aborted) throw cause;
    throw new ApiError(
      timedOut
        ? `The download did not complete within ${timeoutMs}ms.`
        : 'Could not reach the application server.',
      { status: 0, code: timedOut ? 'API_TIMEOUT' : 'API_UNREACHABLE', cause },
    );
  } finally {
    abort.cleanup();
  }
}
