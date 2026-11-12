'use client';

import { Loader2, Search, X } from 'lucide-react';
import * as React from 'react';

import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';

import { type SearchState, normaliseWords, withChange } from '../params';
import { useSearchNavigation } from './search-transition';

/** How long typing must pause before the page searches. */
const DEBOUNCE_MS = 400;

/**
 * The words to search for.
 *
 * They go into the address, like every facet, so a search is a link. Typing is
 * debounced, because every committed keystroke is a search; Enter searches at
 * once. The box follows the address when it changes from elsewhere (Back, or a
 * link from the command palette) without fighting what is being typed.
 */
export function SearchBox({ state }: { state: SearchState }) {
  const { go, pending } = useSearchNavigation();
  const [term, setTerm] = React.useState(state.q);
  const inputRef = React.useRef<HTMLInputElement>(null);
  const hintId = React.useId();

  React.useEffect(() => {
    setTerm(state.q);
  }, [state.q]);

  const commit = React.useCallback(
    (value: string) => {
      const words = normaliseWords(value);
      if (words === state.q) return;
      go(withChange(state, { q: words }));
    },
    [go, state],
  );

  React.useEffect(() => {
    if (normaliseWords(term) === state.q) return;
    const timer = setTimeout(() => commit(term), DEBOUNCE_MS);
    return () => clearTimeout(timer);
  }, [term, state.q, commit]);

  return (
    <div className="space-y-1.5">
      <div className="relative">
        <Search
          className="text-muted-foreground pointer-events-none absolute left-3.5 top-1/2 size-4 -translate-y-1/2"
          aria-hidden
        />
        <Input
          ref={inputRef}
          type="search"
          value={term}
          maxLength={200}
          onChange={(event) => setTerm(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter') {
              event.preventDefault();
              commit(term);
            }
          }}
          placeholder="Search the words people said…"
          aria-label="Search messages"
          aria-describedby={hintId}
          className="h-11 pl-10 pr-10 text-base sm:text-sm [&::-webkit-search-cancel-button]:hidden"
        />
        {pending ? (
          <Loader2
            className="text-muted-foreground absolute right-3.5 top-1/2 size-4 -translate-y-1/2 animate-spin motion-reduce:animate-none"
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
              inputRef.current?.focus();
            }}
          >
            <X aria-hidden />
            <span className="sr-only">Clear the words</span>
          </Button>
        ) : null}
      </div>
      <p id={hintId} className="text-muted-foreground text-xs">
        Words match their other forms (“trapped” finds “trap”). Use “quotes” for a phrase,{' '}
        <span className="font-mono">-word</span> to leave a word out, and{' '}
        <span className="font-mono">or</span> for either.
      </p>
    </div>
  );
}
