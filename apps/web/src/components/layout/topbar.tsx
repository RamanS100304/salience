'use client';

import type { CurrentUser } from '@salience/contracts';
import { Menu, Search } from 'lucide-react';

import { Breadcrumbs } from '@/components/layout/breadcrumbs';
import { ThemeToggle } from '@/components/layout/theme-toggle';
import { UserMenu } from '@/components/layout/user-menu';
import { Button } from '@/components/ui/button';
import { Kbd } from '@/components/ui/kbd';
import { useModifierKeyLabel } from '@/hooks/use-platform';
import { useUiStore } from '@/stores/ui-store-provider';

/**
 * The application's top bar.
 *
 * It carries location on the left and identity on the right, with the command
 * palette between them — the arrangement every tool this product is measured
 * against uses, because it puts "where am I" and "who am I" at opposite ends
 * and never moves them.
 *
 * The palette trigger is a visible control, not only a shortcut. A keyboard
 * shortcut nobody is told about is a feature only its author uses, so the
 * button states the shortcut it duplicates.
 */
export function Topbar({ user }: { user: CurrentUser }) {
  const setMobileNavOpen = useUiStore((state) => state.setMobileNavOpen);
  const setCommandPaletteOpen = useUiStore((state) => state.setCommandPaletteOpen);
  const modifier = useModifierKeyLabel();

  return (
    <header className="glass border-border sticky top-0 z-30 flex h-14 shrink-0 items-center gap-3 border-b px-4 sm:px-6">
      <Button
        variant="ghost"
        size="icon"
        className="text-muted-foreground -ml-1 size-9 lg:hidden"
        onClick={() => setMobileNavOpen(true)}
        aria-label="Open navigation"
      >
        <Menu aria-hidden />
      </Button>

      <Breadcrumbs />

      <div className="ml-auto flex items-center gap-1.5 sm:gap-2">
        <button
          type="button"
          onClick={() => setCommandPaletteOpen(true)}
          className="border-border bg-surface/60 text-muted-foreground hover:text-foreground hover:border-border focus-visible:ring-ring/40 ease-pulse hidden items-center gap-2 rounded-lg border py-1.5 pl-2.5 pr-2 text-sm transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 sm:flex"
        >
          <Search className="size-3.5" aria-hidden />
          <span className="pr-6">Search…</span>
          <span className="flex items-center gap-0.5">
            <Kbd>{modifier}</Kbd>
            <Kbd>K</Kbd>
          </span>
        </button>

        <Button
          variant="ghost"
          size="icon"
          className="text-muted-foreground size-9 sm:hidden"
          onClick={() => setCommandPaletteOpen(true)}
          aria-label="Search pages and actions"
        >
          <Search aria-hidden />
        </Button>

        <ThemeToggle />
        <UserMenu user={user} />
      </div>
    </header>
  );
}
