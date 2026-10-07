'use client';

import type { CurrentUser } from '@salience/contracts';

import { CommandPalette } from '@/components/layout/command-palette';
import { MobileNav } from '@/components/layout/mobile-nav';
import { visibleSections } from '@/components/layout/nav-config';
import { Sidebar } from '@/components/layout/sidebar';
import { TimeZoneSync } from '@/components/layout/time-zone-sync';
import { Topbar } from '@/components/layout/topbar';
import { PageTransition } from '@/components/motion/page-transition';
import { TooltipProvider } from '@/components/ui/tooltip';
import { UiStoreProvider } from '@/stores/ui-store-provider';

/**
 * The authenticated application shell.
 *
 * A client component that receives the signed-in user as plain data and renders
 * server-rendered pages as `children`. That split is the point: the shell needs
 * interactivity (a collapsible rail, a palette, a menu) while every page inside
 * it stays a Server Component and streams. Passing pages through as `children`
 * rather than importing them keeps that boundary intact.
 *
 * The permission filter runs here rather than on the server because navigation
 * items carry icon *components*, which cannot cross the server/client boundary
 * as props. Only the permission strings cross; the shell resolves them.
 *
 * Layout: a fixed-height flex frame with exactly one scroll container. Letting
 * the document scroll instead would take the sticky top bar with it on iOS and
 * lose the reading position on every navigation.
 */
interface AppShellProps {
  user: CurrentUser;
  /** Read from the sidebar cookie on the server, so the first paint is right. */
  defaultSidebarCollapsed: boolean;
  children: React.ReactNode;
}

export function AppShell({ user, defaultSidebarCollapsed, children }: AppShellProps) {
  const sections = visibleSections(user.permissions);

  return (
    <UiStoreProvider sidebarCollapsed={defaultSidebarCollapsed}>
      <TooltipProvider delayDuration={250} skipDelayDuration={0}>
        {/* The first thing a keyboard user reaches. Without it, every page
            begins with a walk through the entire navigation. */}
        <a
          href="#main"
          className="bg-primary text-primary-foreground sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[60] focus:rounded-lg focus:px-4 focus:py-2 focus:text-sm focus:font-medium"
        >
          Skip to content
        </a>

        <div className="bg-background flex h-dvh overflow-hidden">
          <Sidebar sections={sections} />
          <MobileNav sections={sections} />

          <div className="flex min-w-0 flex-1 flex-col">
            <Topbar user={user} />

            <main id="main" className="flex-1 overflow-y-auto">
              <div className="mx-auto w-full max-w-7xl px-4 py-8 sm:px-6 lg:px-8">
                <PageTransition>{children}</PageTransition>
              </div>
            </main>
          </div>

          <CommandPalette user={user} />
          <TimeZoneSync />
        </div>
      </TooltipProvider>
    </UiStoreProvider>
  );
}
