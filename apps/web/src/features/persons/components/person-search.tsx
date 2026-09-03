'use client';

import { Loader2, Search, X } from 'lucide-react';
import { usePathname, useRouter, useSearchParams } from 'next/navigation';
import * as React from 'react';

import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { patchQuery } from '@/lib/table/state';
import { SEARCH_PARAM, searchPatch } from '@/lib/table/search-params';

/**
 * Free-text filter over the subject list.
 *
 * The term goes into the URL, not into component state, for the same reasons
 * sort and page do (`lib/table/state`): a filtered list is a link, the back
 * button undoes a search, and the server component re-renders from the API
 * rather than the client filtering rows it does not have — the list is
 * paginated, so client-side filtering would search one page of twenty-five and
 * confidently report nothing found.
 *
 * Typing is debounced because every keystroke would otherwise be a navigation
 * and a query. `useTransition` keeps the old results on screen while the new
 * ones load instead of flashing a skeleton on every letter.
 */
export function PersonSearch({ placeholder = 'Search subjects…' }: { placeholder?: string }) {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const [isPending, startTransition] = React.useTransition();

  const urlTerm = searchParams.get(SEARCH_PARAM) ?? '';
  const [term, setTerm] = React.useState(urlTerm);

  // Follow the URL when it changes from somewhere else — the back button, or a
  // "clear filters" control — without fighting what is being typed.
  React.useEffect(() => {
    setTerm(urlTerm);
  }, [urlTerm]);

  const commit = React.useCallback(
    (value: string) => {
      const query = patchQuery(searchParams, searchPatch(value));
      startTransition(() => {
        router.replace(query ? `${pathname}?${query}` : pathname, { scroll: false });
      });
    },
    [pathname, router, searchParams],
  );

  React.useEffect(() => {
    if (term === urlTerm) return;
    const timer = setTimeout(() => commit(term), 300);
    return () => clearTimeout(timer);
  }, [term, urlTerm, commit]);

  return (
    <div className="relative w-full sm:w-72">
      <Search
        className="text-muted-foreground pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2"
        aria-hidden
      />
      <Input
        type="search"
        value={term}
        onChange={(event) => setTerm(event.target.value)}
        // Enter commits immediately rather than waiting out the debounce.
        onKeyDown={(event) => {
          if (event.key === 'Enter') {
            event.preventDefault();
            commit(term);
          }
        }}
        placeholder={placeholder}
        aria-label={placeholder}
        className="pl-9 pr-9 [&::-webkit-search-cancel-button]:hidden"
      />

      {isPending ? (
        <Loader2
          className="text-muted-foreground absolute right-3 top-1/2 size-4 -translate-y-1/2 animate-spin"
          aria-hidden
        />
      ) : term ? (
        <Button
          type="button"
          variant="ghost"
          size="icon"
          className="absolute right-1 top-1/2 size-8 -translate-y-1/2"
          onClick={() => {
            setTerm('');
            commit('');
          }}
          aria-label="Clear search"
        >
          <X aria-hidden />
        </Button>
      ) : null}
    </div>
  );
}
