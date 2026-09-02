import { Activity } from 'lucide-react';
import Link from 'next/link';

import { logoutAction } from '@/features/auth/actions';
import { APP_NAME } from '@/lib/constants';

/**
 * The authenticated shell.
 *
 * Deliberately minimal in M1: a top bar and a content area. M2 replaces this
 * with the full application shell — collapsible sidebar, command palette,
 * breadcrumbs — and every page rendered inside it keeps working unchanged.
 */
export default function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-dvh flex-col">
      <header className="glass border-border sticky top-0 z-40 border-b">
        <div className="mx-auto flex h-14 w-full max-w-5xl items-center justify-between px-6">
          <Link href="/account" className="inline-flex items-center gap-2 text-sm font-medium">
            <span className="border-border bg-surface flex size-7 items-center justify-center rounded-lg border">
              <Activity className="text-primary size-3.5" aria-hidden />
            </span>
            {APP_NAME}
          </Link>

          <form action={logoutAction}>
            <button
              type="submit"
              className="text-muted-foreground hover:text-foreground focus-visible:ring-ring/40 rounded-md px-2 py-1 text-sm transition-colors focus-visible:outline-none focus-visible:ring-2"
            >
              Sign out
            </button>
          </form>
        </div>
      </header>

      <main className="mx-auto w-full max-w-5xl flex-1 px-6 py-10">{children}</main>
    </div>
  );
}
