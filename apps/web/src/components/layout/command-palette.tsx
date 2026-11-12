'use client';

import type { CurrentUser } from '@salience/contracts';
import {
  FileSearch,
  Link2,
  LogOut,
  MessageSquareText,
  MessagesSquare,
  Moon,
  PanelLeft,
  Sun,
  UserRound,
  UsersRound,
} from 'lucide-react';
import { useTheme } from 'next-themes';
import { useRouter } from 'next/navigation';
import { useCallback, useState, useTransition } from 'react';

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
import { Snippet } from '@/features/search/components/snippet';
import { useQuickSearch } from '@/features/search/hooks';
import { EMPTY_SEARCH, messageHref, searchHref } from '@/features/search/params';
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
 * Since M8 it is also global search (ADR-076): from two characters typed, the
 * people, conversations and messages the reader can read appear above the
 * pages and actions, and one entry opens the full search page with the same
 * words. cmdk filters every item by its `value`, so a result's value begins
 * with what was typed: the API has already decided it matches (by stem, or
 * inside a word), and cmdk must not hide it for not containing the letters.
 * Ratings are not shown here; the palette is for going somewhere.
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

  const [typed, setTyped] = useState('');
  const search = useQuickSearch(typed);
  const found = search.data;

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
    <CommandDialog
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (!next) setTyped('');
      }}
    >
      <CommandInput
        placeholder="Search people, conversations, messages and pages…"
        value={typed}
        onValueChange={setTyped}
      />

      <CommandList>
        <CommandEmpty>No matching page or action.</CommandEmpty>

        {search.enabled ? (
          <>
            <CommandGroup heading="Search">
              <CommandItem
                value={`${typed} search all messages`}
                onSelect={() =>
                  run(() => router.push(searchHref({ ...EMPTY_SEARCH, q: search.words })))
                }
              >
                <FileSearch aria-hidden />
                <span className="flex-1 truncate">Search messages for “{search.words}”</span>
                <span className="text-muted-foreground text-xs" aria-live="polite">
                  {search.loading
                    ? 'Searching…'
                    : search.failed
                      ? 'Search is unavailable'
                      : found && !search.stale
                        ? `${found.message_total} found`
                        : ''}
                </span>
              </CommandItem>
            </CommandGroup>

            {found && found.people.length > 0 ? (
              <CommandGroup heading="People">
                {found.people.map((person) => (
                  <CommandItem
                    key={person.id}
                    value={`${typed} person ${person.id}`}
                    onSelect={() => run(() => router.push(`/persons/${person.id}`))}
                  >
                    <UsersRound aria-hidden />
                    <span className="truncate font-medium">{person.code}</span>
                    {person.description ? (
                      <span className="text-muted-foreground truncate text-xs">
                        {person.description}
                      </span>
                    ) : null}
                  </CommandItem>
                ))}
              </CommandGroup>
            ) : null}

            {found && found.conversations.length > 0 ? (
              <CommandGroup heading="Conversations">
                {found.conversations.map((conversation) => (
                  <CommandItem
                    key={conversation.id}
                    value={`${typed} conversation ${conversation.id}`}
                    onSelect={() =>
                      run(() =>
                        router.push(
                          `/persons/${conversation.person_id}/sessions/${conversation.id}`,
                        ),
                      )
                    }
                  >
                    <MessagesSquare aria-hidden />
                    <span className="flex-1 truncate">{conversation.title}</span>
                    <span className="text-muted-foreground text-xs">
                      {conversation.person_code}
                    </span>
                  </CommandItem>
                ))}
              </CommandGroup>
            ) : null}

            {found && found.messages.length > 0 ? (
              <CommandGroup heading="Messages">
                {found.messages.map((hit) => (
                  <CommandItem
                    key={hit.message_id}
                    value={`${typed} message ${hit.message_id}`}
                    onSelect={() => run(() => router.push(messageHref(hit)))}
                    className="items-start"
                  >
                    <MessageSquareText aria-hidden className="mt-0.5" />
                    <span className="min-w-0 flex-1">
                      <Snippet parts={hit.snippet} className="line-clamp-2 text-[13px]" />
                      <span className="text-muted-foreground block truncate text-xs">
                        {hit.person_code} · {hit.session_title} · message {hit.sequence_no}
                      </span>
                    </span>
                  </CommandItem>
                ))}
              </CommandGroup>
            ) : null}
          </>
        ) : null}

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
