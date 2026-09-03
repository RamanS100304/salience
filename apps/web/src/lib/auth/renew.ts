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
 * Exchanges in flight, keyed by the refresh token being presented.
 *
 * Entries are removed when the exchange settles, so this never grows beyond the
 * number of renewals happening at one instant.
 */
const inFlight = new Map<string, Promise<TokenPair | null>>();

export interface RenewalContext {
  /** Forwarded so the API records the real client on the rotated session. */
  userAgent?: string | null;
  forwardedFor?: string | null;
}

async function exchange(refreshToken: string, context: RenewalContext): Promise<TokenPair | null> {
  const apiUrl = process.env.API_INTERNAL_URL;
  if (!apiUrl) return null;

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
    });
    if (!response.ok) return null;
    return (await response.json()) as TokenPair;
  } catch {
    // The API being unreachable is not a reason to destroy a valid session.
    return null;
  }
}

/** Exchange a refresh token for a new pair, joining any exchange already running. */
export function renewSession(
  refreshToken: string,
  context: RenewalContext = {},
): Promise<TokenPair | null> {
  const existing = inFlight.get(refreshToken);
  if (existing) return existing;

  const promise = exchange(refreshToken, context).finally(() => {
    inFlight.delete(refreshToken);
  });
  inFlight.set(refreshToken, promise);
  return promise;
}
