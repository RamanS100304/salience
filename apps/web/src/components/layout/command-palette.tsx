'use client';

import type { CurrentUser } from '@salience/contracts';
import { Link2, LogOut, Moon, PanelLeft, Sun, UserRound } from 'lucide-react';
import { useTheme } from 'next-themes';
import { useRouter } from 'next/navigation';
import { useCallback, useTransition } from 'react';

import { visibleSections } from '@/components/layout/nav-config';
import {
  CommandDialog,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
  CommandSeparator,
} from '@/components/ui/command';
import { Kbd } from '@/components/ui/kbd';
import { logoutAction } from '@/features/auth/actions';
import { useHotkey } from '@/hooks/use-hotkey';
import { useModifierKeyLabel } from '@/hooks/use-platform';
import { notify } from '@/lib/toast';
import { useUiStore } from '@/stores/ui-store-provider';

/**
 * ⌘K.
 *
 * The palette is the product's keyboard surface: everywhere you can go and
 * everything you can do, one keystroke away, without learning a second set of
 * shortcuts. It is built on the same navigation model as the sidebar
 * (`nav-config`), so a destination cannot exist in one and be missing from the
 * other.
 *
 * It is also where global search lands in M8. The structure anticipates that —
 * results become another `CommandGroup` above these two, and nothing here has
 * to move.
 */
export function CommandPalette({ user }: { user: CurrentUser }) {
  const router = useRouter();
  const { resolvedTheme, setTheme } = useTheme();
  const [, startTransition] = useTransition();
  const modifier = useModifierKeyLabel();

  const open = useUiStore((state) => state.commandPaletteOpen);
  const setOpen = useUiStore((state) => state.setCommandPaletteOpen);
  const toggle = useUiStore((state) => state.toggleCommandPalette);
  const toggleSidebar = useUiStore((state) => state.toggleSidebar);

  // `allowInFormField` so the shortcut also closes the palette from inside its
  // own search box, which is where the user's focus is when they press it.
  useHotkey('k', toggle, { mod: true, allowInFormField: true });

  const run = useCallback(
    (action: () => void) => {
      setOpen(false);
      action();
    },
    [setOpen],
  );

  const sections = visibleSections(user.permissions);
  const isDark = resolvedTheme !== 'light';

  return (
    <CommandDialog open={open} onOpenChange={setOpen}>
      <CommandInput placeholder="Search pages and actions…" />

      <CommandList>
        <CommandEmpty>No matching page or action.</CommandEmpty>

        {sections.map((section) => (
          <CommandGroup key={section.id} heading={section.label}>
            {section.items.map((item) => {
              const Icon = item.icon;
              return (
                <CommandItem
                  key={item.href}
                  // cmdk matches on this string, so the description and the
                  // keywords are searchable, not just the label.
                  value={`${item.label} ${item.description} ${(item.keywords ?? []).join(' ')}`}
                  onSelect={() => run(() => router.push(item.href))}
                >
                  <Icon aria-hidden />
                  <span className="flex-1 truncate">{item.label}</span>
                  <span className="text-muted-foreground truncate text-xs">
                    {item.status === 'planned' ? item.module : item.description}
                  </span>
                </CommandItem>
              );
            })}
          </CommandGroup>
        ))}

        <CommandSeparator />

        <CommandGroup heading="Actions">
          <CommandItem
            value="account profile sessions"
            onSelect={() => run(() => router.push('/account'))}
          >
            <UserRound aria-hidden />
            Account and sessions
          </CommandItem>

          <CommandItem
            value="theme dark light appearance"
            onSelect={() =>
              run(() => {
                setTheme(isDark ? 'light' : 'dark');
                notify.info(`Switched to the ${isDark ? 'light' : 'dark'} theme`);
              })
            }
          >
            {isDark ? <Sun aria-hidden /> : <Moon aria-hidden />}
            Switch to the {isDark ? 'light' : 'dark'} theme
          </CommandItem>

          <CommandItem value="sidebar collapse expand" onSelect={() => run(toggleSidebar)}>
            <PanelLeft aria-hidden />
            Toggle the sidebar
          </CommandItem>

          <CommandItem
            value="copy link share url"
            onSelect={() =>
              run(() => {
                // A filtered, sorted view is a URL by design (lib/table/state).
                // Copying it is how one analyst hands a view to another.
                void navigator.clipboard
                  .writeText(window.location.href)
                  .then(() =>
                    notify.success('Link copied', 'Anyone with access can open this view.'),
                  )
                  .catch(() => notify.error('Could not copy the link'));
              })
            }
          >
            <Link2 aria-hidden />
            Copy a link to this page
          </CommandItem>

          <CommandItem
            value="sign out log out"
            onSelect={() =>
              run(() =>
                startTransition(() => {
                  void logoutAction();
                }),
              )
            }
          >
            <LogOut aria-hidden />
            Sign out
          </CommandItem>
        </CommandGroup>
      </CommandList>

      <div className="border-border text-muted-foreground flex items-center justify-between gap-4 border-t px-4 py-2.5 text-xs">
        <span className="flex items-center gap-1.5">
          <Kbd>↑</Kbd>
          <Kbd>↓</Kbd>
          to navigate
        </span>
        <span className="flex items-center gap-1.5">
          <Kbd>↵</Kbd>
          to select
          <span className="px-1">·</span>
          <Kbd>{modifier}</Kbd>
          <Kbd>K</Kbd>
          to close
        </span>
      </div>
    </CommandDialog>
  );
}
