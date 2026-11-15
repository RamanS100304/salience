import type { TokenPair } from '@salience/contracts';

/**
 * Refresh-token renewal, performed at most once per token per runtime.
 *
 * ## Why this file exists
 *
 * The API rotates refresh tokens and detects reuse: presenting a token that has
 * already been exchanged revokes the entire family and signs the user out
 * (`auth_service.py`, `REASON_REUSE`). There is no grace window, and that is the
 * correct security posture — a replayed refresh token is indistinguishable from
 * a stolen one.
 *
 * It is also a hazard the moment a page makes more than one request at a time,
 * which is exactly what M3b introduced. Two concurrent calls that both find the
 * access cookie missing would both present the *same* refresh token; the first
 * rotates it, the second looks like a replay, and the user is thrown out of a
 * working session by their own transcript loading in parallel with a mutation.
 *
 * De-duplicating by token value collapses that race: the first caller performs
 * the exchange, every concurrent caller awaits the same promise, and all of them
 * receive the same new pair.
 *
 * ## What this does not fix
 *
 * The map is per module instance, so it de-duplicates within one runtime.
 * Middleware runs in the Edge runtime and the BFF proxy runs in Node, which are
 * separate instances — a page navigation racing a client fetch could still
 * produce two exchanges. That residual race is narrowed structurally instead:
 * `middleware.ts` no longer runs on `/api/proxy`, so exactly one layer owns
 * renewal for each class of request. Page and RSC requests are renewed by
 * middleware; client data requests are renewed by the proxy.
 *
 * Closing it completely needs a short reuse grace window on the API — accepting
 * a token for a few seconds after its own rotation and returning the successor.
 * That is a backend change and is recorded as an M10 hardening item rather than
 * smuggled into a frontend module.
 */

/**
 * What a renewal came to, as its callers must tell the cases apart.
 *
 * - `renewed`: a new pair.
 * - `refused`: the API answered and said no (revoked, expired, or flagged for
 *   reuse). Only this signs the user out.
 * - `unavailable`: the API could not be asked, did not answer in time, or failed
 *   (a 5xx, such as its database not answering, ADR-083). The session may be
 *   perfectly valid, so the cookies are kept and the caller shows an error the
 *   user can retry (ADR-084). Before, both of these signed the user out.
 */
export type Renewal =
  { outcome: 'renewed'; tokens: TokenPair } | { outcome: 'refused' } | { outcome: 'unavailable' };

/**
 * The same bound as every other call to the API (`NEXT_PUBLIC_API_TIMEOUT_MS`).
 * Read directly rather than through `lib/env.ts`, which this Edge module does
 * not load; a `NEXT_PUBLIC_` value is inlined at build time.
 */
const TIMEOUT_MS = Number(process.env.NEXT_PUBLIC_API_TIMEOUT_MS) || 15_000;

/** At or above this, the API failed to answer rather than refusing. */
const SERVER_ERROR = 500;

/**
 * Exchanges in flight, keyed by the refresh token being presented.
 *
 * Entries are removed when the exchange settles, so this never grows beyond the
 * number of renewals happening at one instant.
 */
const inFlight = new Map<string, Promise<Renewal>>();

export interface RenewalContext {
  /** Forwarded so the API records the real client on the rotated session. */
  userAgent?: string | null;
  forwardedFor?: string | null;
}

async function exchange(refreshToken: string, context: RenewalContext): Promise<Renewal> {
  const apiUrl = process.env.API_INTERNAL_URL;
  if (!apiUrl) return { outcome: 'unavailable' };

  try {
    const response = await fetch(`${apiUrl}/api/v1/auth/refresh`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Forwarded-For': context.forwardedFor ?? '',
        'User-Agent': context.userAgent ?? '',
      },
      body: JSON.stringify({ refresh_token: refreshToken }),
      cache: 'no-store',
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    if (response.ok) return { outcome: 'renewed', tokens: (await response.json()) as TokenPair };
    return { outcome: response.status >= SERVER_ERROR ? 'unavailable' : 'refused' };
  } catch {
    // Unreachable, or no answer in time: not a reason to destroy a valid session.
    return { outcome: 'unavailable' };
  }
}

/** Exchange a refresh token for a new pair, joining any exchange already running. */
export function renewSession(refreshToken: string, context: RenewalContext = {}): Promise<Renewal> {
  const existing = inFlight.get(refreshToken);
  if (existing) return existing;

  const promise = exchange(refreshToken, context).finally(() => {
    inFlight.delete(refreshToken);
  });
  inFlight.set(refreshToken, promise);
  return promise;
}
