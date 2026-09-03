import 'server-only';

import { cache } from 'react';

import type { CurrentUser, Permission } from '@salience/contracts';

import { endpoints } from '@/lib/api/endpoints';
import { ApiError } from '@/lib/api/problem';
import { serverFetch } from '@/lib/api/server';
import { notFound, redirect } from 'next/navigation';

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

/**
 * The signed-in user, or a 404 if they lack a capability.
 *
 * The route-level half of the two-layer rule in §6.3. `<RoleGate>` and the
 * navigation filter hide controls a user cannot use, but hiding a link does not
 * protect a route — anyone can type a URL. Every page whose navigation entry
 * declares a permission asserts the same permission here, so the sidebar and
 * the router cannot disagree about what a role may reach.
 *
 * This is still not the security boundary: the API resolves permissions
 * independently on every request and is the only thing that actually decides.
 * What this prevents is the *interface* being inconsistent with itself.
 *
 * `notFound()` rather than a dedicated 403 page, deliberately. The shell's
 * not-found state already says "that page does not exist, or your role does not
 * give you access to it", which is the honest description of both cases and
 * does not confirm the existence of an administrative surface to someone who
 * cannot use it.
 */
export async function requirePermission(permission: Permission): Promise<CurrentUser> {
  const user = await getCurrentUser();
  if (!user.permissions.includes(permission)) notFound();
  return user;
}
