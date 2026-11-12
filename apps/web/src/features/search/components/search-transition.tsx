'use client';

import { useRouter } from 'next/navigation';
import { createContext, use, useCallback, useMemo, useTransition } from 'react';

import { cn } from '@/lib/utils';

import { type SearchState, searchHref } from '../params';

/**
 * A change to the search keeps the page's frame (ADR-060, ADR-074).
 *
 * Every control writes the address, and the Server Component searches again.
 * While it does, the old results stay where they are, dimmed and marked busy:
 * no skeleton flash, no layout jump, and the box and the facets stay usable.
 * The page has no `<Suspense>` boundary and no `loading.tsx`: either made a
 * navigation stick on `/reports` (ADR-074).
 *
 * `push`, not `replace`: a search is a place someone went, and Back should
 * return to the search before it, as it does in any search engine.
 */

interface SearchNavigation {
  pending: boolean;
  go: (state: SearchState) => void;
}

const Context = createContext<SearchNavigation | null>(null);

export function SearchTransition({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [pending, startTransition] = useTransition();
  const go = useCallback(
    (state: SearchState) => {
      startTransition(() => {
        router.push(searchHref(state), { scroll: false });
      });
    },
    [router],
  );
  const value = useMemo(() => ({ pending, go }), [pending, go]);
  return <Context value={value}>{children}</Context>;
}

export function useSearchNavigation(): SearchNavigation {
  const value = use(Context);
  if (!value) throw new Error('useSearchNavigation must be used inside <SearchTransition>');
  return value;
}

/** The results a search draws. Dimmed, and marked busy, while new ones load. */
export function SearchContent({ children }: { children: React.ReactNode }) {
  const { pending } = useSearchNavigation();
  return (
    <div
      aria-busy={pending}
      data-search-pending={pending || undefined}
      className={cn(
        'space-y-4 transition-opacity duration-150',
        pending && 'pointer-events-none opacity-60',
      )}
    >
      {children}
    </div>
  );
}
