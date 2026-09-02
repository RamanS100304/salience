import 'server-only';

import { cache } from 'react';

import type { CurrentUser } from '@pulseai/contracts';

import { endpoints } from '@/lib/api/endpoints';
import { ApiError } from '@/lib/api/problem';
import { serverFetch } from '@/lib/api/server';
import { redirect } from 'next/navigation';

/**
 * The signed-in user, fetched once per request.
 *
 * `cache()` memoises for the lifetime of a single render, which is what makes
 * it safe for the shell *and* a page inside it to ask for the user
 * independently. Without it, every authenticated page would cost two
 * round-trips to `/auth/me` — one for the layout's user menu and one for the
 * page's own needs — and the two could disagree if a session expired between
 * them.
 *
 * A 401 here is terminal rather than retryable: `middleware.ts` has already had
 * its chance to renew before this render began, so an unauthenticated answer
 * means the family is genuinely gone — revoked, expired, or flagged for reuse.
 */
export const getCurrentUser = cache(async (): Promise<CurrentUser> => {
  try {
    return await serverFetch<CurrentUser>(endpoints.auth.me());
  } catch (error) {
    if (error instanceof ApiError && (error.isUnauthorized || error.isForbidden)) {
      redirect('/login');
    }
    throw error;
  }
});
