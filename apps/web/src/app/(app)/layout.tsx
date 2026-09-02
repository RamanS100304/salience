import { cookies } from 'next/headers';

import { AppShell } from '@/components/layout/app-shell';
import { getCurrentUser } from '@/features/auth/queries';
import { SIDEBAR_COOKIE, parseSidebarCookie } from '@/lib/ui/sidebar';

/**
 * The authenticated shell's server half.
 *
 * It does two things and delegates everything else: it resolves the signed-in
 * user, and it reads the sidebar preference out of the request's cookies so the
 * shell's first painted frame is already the right shape.
 *
 * Fetching the user *here* rather than in each page means the navigation, the
 * user menu and the command palette are populated before any page renders, and
 * `getCurrentUser` is request-cached so a page that also needs the user does
 * not pay for a second call.
 */
export default async function AppLayout({ children }: { children: React.ReactNode }) {
  const [user, cookieStore] = await Promise.all([getCurrentUser(), cookies()]);
  const sidebarCollapsed = parseSidebarCookie(cookieStore.get(SIDEBAR_COOKIE)?.value);

  return (
    <AppShell user={user} defaultSidebarCollapsed={sidebarCollapsed}>
      {children}
    </AppShell>
  );
}
