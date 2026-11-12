'use client';

import { ChevronDown, CircleHelp, X } from 'lucide-react';
import * as React from 'react';

import { Button } from '@/components/ui/button';
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { ROLE_LABELS } from '@/features/analysis/notes';
import { EMOTION_ORDER, EMOTION_TOKENS, RISK_ORDER } from '@/lib/design/tokens';
import { formatDate } from '@/lib/format';
import { cn } from '@/lib/utils';
import type { ReviewState, SearchFacets, SearchSort } from '@/types/api';

import {
  type SearchState,
  activeFacetCount,
  isIsoDate,
  toggled,
  withChange,
  withoutFacets,
} from '../params';
import { useSearchNavigation } from './search-transition';

/**
 * The facets (M8, ADR-076), in the clinical view (ADR-063).
 *
 * Risk is a level, never a confidence slider: a reader filters by High,
 * Medium and Low, and by "Uncertain" — a rating below their own threshold,
 * the same line every other page draws. Review is the dashboard's: "Awaiting
 * review" is a High at or above the threshold with no reviewer note.
 *
 * Every control writes the address. Values within one facet are alternatives;
 * different facets must all hold. Each facet in force is listed below the
 * controls as a chip that removes it, so what is being searched for is always
 * written out.
 */
export function SearchFilters({
  state,
  facets,
}: {
  state: SearchState;
  /** `null` when the values could not be loaded: the reviewer and tag menus say so. */
  facets: SearchFacets | null;
}) {
  const { go } = useSearchNavigation();
  const set = (change: Partial<SearchState>) => go(withChange(state, change));

  return (
    <section aria-label="Filters" className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <Segment label="Risk">
          {RISK_ORDER.map((level) => (
            <Toggle
              key={level}
              pressed={state.risk.includes(level)}
              onClick={() => set({ risk: toggled(state.risk, level) })}
            >
              {level}
            </Toggle>
          ))}
        </Segment>

        <Toggle
          pressed={state.uncertain}
          onClick={() => set({ uncertain: !state.uncertain })}
          title="Ratings the model was unsure of: below your high-risk threshold"
          bordered
        >
          <CircleHelp aria-hidden className="size-3.5" />
          Uncertain
        </Toggle>

        <Segment label="Review">
          {(
            [
              [null, 'Any'],
              ['awaiting', 'Awaiting review'],
              ['reviewed', 'Reviewed'],
            ] as [ReviewState | null, string][]
          ).map(([value, label]) => (
            <Toggle
              key={label}
              pressed={state.review === value}
              onClick={() => set({ review: value })}
              radio
            >
              {label}
            </Toggle>
          ))}
        </Segment>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <Menu label="Emotion" count={state.emotion.length}>
          {EMOTION_ORDER.map((emotion) => (
            <DropdownMenuCheckboxItem
              key={emotion}
              checked={state.emotion.includes(emotion)}
              onSelect={(event) => event.preventDefault()}
              onCheckedChange={() => set({ emotion: toggled(state.emotion, emotion) })}
            >
              {EMOTION_TOKENS[emotion].label}
            </DropdownMenuCheckboxItem>
          ))}
        </Menu>

        <Menu label="Notes by" count={state.author.length}>
          {facets === null ? (
            <MenuNote>The list of reviewers could not be loaded.</MenuNote>
          ) : facets.authors.length === 0 ? (
            <MenuNote>No one has written a note on a message you can read.</MenuNote>
          ) : (
            facets.authors.map((author) => (
              <DropdownMenuCheckboxItem
                key={author.id}
                checked={state.author.includes(author.id)}
                onSelect={(event) => event.preventDefault()}
                onCheckedChange={() => set({ author: toggled(state.author, author.id) })}
              >
                <span className="min-w-0 flex-1 truncate">{author.full_name}</span>
                <span className="text-muted-foreground text-xs">{ROLE_LABELS[author.role]}</span>
              </DropdownMenuCheckboxItem>
            ))
          )}
        </Menu>

        <Menu label="Tags" count={state.tag.length}>
          {facets === null ? (
            <MenuNote>The list of tags could not be loaded.</MenuNote>
          ) : facets.tags.length === 0 ? (
            <MenuNote>No message you can read has a tag yet.</MenuNote>
          ) : (
            facets.tags.map((tag) => {
              const checked = state.tag.some((t) => t.toLowerCase() === tag.name.toLowerCase());
              return (
                <DropdownMenuCheckboxItem
                  key={tag.name}
                  checked={checked}
                  onSelect={(event) => event.preventDefault()}
                  onCheckedChange={() =>
                    set({
                      tag: checked
                        ? state.tag.filter((t) => t.toLowerCase() !== tag.name.toLowerCase())
                        : [...state.tag, tag.name],
                    })
                  }
                >
                  <span className="min-w-0 flex-1 truncate">{tag.name}</span>
                  <span className="text-muted-foreground text-xs tabular-nums">{tag.messages}</span>
                </DropdownMenuCheckboxItem>
              );
            })
          )}
        </Menu>

        <DateRange state={state} onChange={set} />

        <SortSelect state={state} onChange={(sort) => set({ sort })} />
      </div>

      <ActiveFacets state={state} facets={facets} />
    </section>
  );
}

// ---------------------------------------------------------------- controls --
function Segment({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div
      role="group"
      aria-label={label}
      className="border-border bg-surface/60 inline-flex items-center gap-0.5 rounded-lg border p-0.5"
    >
      <span className="text-muted-foreground px-2 text-xs font-medium">{label}</span>
      {children}
    </div>
  );
}

function Toggle({
  pressed,
  onClick,
  children,
  title,
  bordered = false,
  radio = false,
}: {
  pressed: boolean;
  onClick: () => void;
  children: React.ReactNode;
  title?: string;
  bordered?: boolean;
  radio?: boolean;
}) {
  return (
    <button
      type="button"
      title={title}
      aria-pressed={radio ? undefined : pressed}
      aria-current={radio && pressed ? 'true' : undefined}
      onClick={onClick}
      className={cn(
        'focus-visible:ring-ring/50 inline-flex h-8 items-center gap-1.5 rounded-md px-2.5 text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2',
        bordered && 'border-border bg-surface/60 border',
        pressed
          ? 'bg-primary/15 text-foreground'
          : 'text-muted-foreground hover:text-foreground hover:bg-accent',
      )}
    >
      {children}
    </button>
  );
}

function Menu({
  label,
  count,
  children,
}: {
  label: string;
  count: number;
  children: React.ReactNode;
}) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="outline" size="sm" className={cn(count > 0 && 'border-primary/40')}>
          {label}
          {count > 0 ? (
            <span className="bg-primary/15 text-foreground rounded px-1.5 tabular-nums">
              {count}
              <span className="sr-only"> chosen</span>
            </span>
          ) : null}
          <ChevronDown aria-hidden className="size-3.5" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="max-h-80 overflow-y-auto">
        <DropdownMenuLabel>{label}</DropdownMenuLabel>
        <DropdownMenuSeparator />
        {children}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function MenuNote({ children }: { children: React.ReactNode }) {
  return <p className="text-muted-foreground max-w-60 px-2 py-1.5 text-xs">{children}</p>;
}

function DateRange({
  state,
  onChange,
}: {
  state: SearchState;
  onChange: (change: Partial<SearchState>) => void;
}) {
  const fromId = React.useId();
  const toId = React.useId();
  const [problem, setProblem] = React.useState<string | null>(null);

  function change(which: 'from' | 'to', value: string) {
    if (value !== '' && !isIsoDate(value)) return;
    const next = { from: state.from, to: state.to, [which]: value === '' ? null : value };
    if (next.from && next.to && next.to < next.from) {
      setProblem('The range must end on or after the day it starts.');
      return;
    }
    setProblem(null);
    onChange(next);
  }

  return (
    <div role="group" aria-label="Sent between" className="flex flex-wrap items-center gap-1.5">
      {/* Each label stays with its box when the row wraps on a phone. */}
      <span className="inline-flex items-center gap-1.5">
        <Label htmlFor={fromId} className="text-muted-foreground text-xs font-medium">
          From
        </Label>
        <Input
          id={fromId}
          type="date"
          key={`from-${state.from ?? ''}`}
          defaultValue={state.from ?? ''}
          onChange={(event) => change('from', event.target.value)}
          className="h-8 w-[9.5rem] text-xs"
        />
      </span>
      <span className="inline-flex items-center gap-1.5">
        <Label htmlFor={toId} className="text-muted-foreground text-xs font-medium">
          to
        </Label>
        <Input
          id={toId}
          type="date"
          key={`to-${state.to ?? ''}`}
          defaultValue={state.to ?? ''}
          min={state.from ?? undefined}
          onChange={(event) => change('to', event.target.value)}
          className="h-8 w-[9.5rem] text-xs"
        />
      </span>
      {problem ? (
        <p role="alert" className="text-destructive w-full text-xs">
          {problem}
        </p>
      ) : null}
    </div>
  );
}

const SORT_LABELS: Record<SearchSort, string> = {
  relevance: 'Best match',
  newest: 'Newest first',
  oldest: 'Oldest first',
};

function SortSelect({
  state,
  onChange,
}: {
  state: SearchState;
  onChange: (sort: SearchSort | null) => void;
}) {
  // With no words there is nothing to rank, and the API sorts newest first.
  const options: SearchSort[] = state.q ? ['relevance', 'newest', 'oldest'] : ['newest', 'oldest'];
  const current: SearchSort =
    state.sort && options.includes(state.sort) ? state.sort : state.q ? 'relevance' : 'newest';
  return (
    <Select
      value={current}
      onValueChange={(value) => {
        const sort = value as SearchSort;
        const isDefault = sort === (state.q ? 'relevance' : 'newest');
        onChange(isDefault ? null : sort);
      }}
    >
      <SelectTrigger aria-label="Order" className="h-8 w-[9.5rem] text-xs sm:ml-auto">
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        {options.map((option) => (
          <SelectItem key={option} value={option}>
            {SORT_LABELS[option]}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

// ------------------------------------------------------------ active facets --
function day(iso: string): string {
  return formatDate(`${iso}T12:00:00Z`, 'UTC');
}

/** Every facet in force as a chip that removes it, and one control that clears them all. */
function ActiveFacets({ state, facets }: { state: SearchState; facets: SearchFacets | null }) {
  const { go } = useSearchNavigation();
  const set = (change: Partial<SearchState>) => go(withChange(state, change));
  if (activeFacetCount(state) === 0) return null;

  const names = new Map(facets?.authors.map((a) => [a.id, a.full_name]) ?? []);
  const chips: { key: string; label: string; remove: () => void }[] = [
    ...state.risk.map((level) => ({
      key: `risk-${level}`,
      label: `${level} risk`,
      remove: () => set({ risk: state.risk.filter((l) => l !== level) }),
    })),
    ...(state.uncertain
      ? [{ key: 'uncertain', label: 'Uncertain', remove: () => set({ uncertain: false }) }]
      : []),
    ...(state.review
      ? [
          {
            key: 'review',
            label: state.review === 'awaiting' ? 'Awaiting review' : 'Reviewed',
            remove: () => set({ review: null }),
          },
        ]
      : []),
    ...state.emotion.map((emotion) => ({
      key: `emotion-${emotion}`,
      label: EMOTION_TOKENS[emotion].label,
      remove: () => set({ emotion: state.emotion.filter((e) => e !== emotion) }),
    })),
    ...state.author.map((id) => ({
      key: `author-${id}`,
      label: `Notes by ${names.get(id) ?? 'someone no longer listed'}`,
      remove: () => set({ author: state.author.filter((a) => a !== id) }),
    })),
    ...state.tag.map((name) => ({
      key: `tag-${name}`,
      label: `Tag: ${name}`,
      remove: () => set({ tag: state.tag.filter((t) => t !== name) }),
    })),
    ...(state.from
      ? [{ key: 'from', label: `From ${day(state.from)}`, remove: () => set({ from: null }) }]
      : []),
    ...(state.to
      ? [{ key: 'to', label: `To ${day(state.to)}`, remove: () => set({ to: null }) }]
      : []),
  ];

  return (
    <ul aria-label="Filters in force" className="flex flex-wrap items-center gap-1.5">
      {chips.map((chip) => (
        <li key={chip.key}>
          <button
            type="button"
            onClick={chip.remove}
            className="border-primary/30 bg-primary/10 hover:bg-primary/15 focus-visible:ring-ring/50 inline-flex h-7 items-center gap-1 rounded-md border px-2 text-xs font-medium focus-visible:outline-none focus-visible:ring-2"
          >
            {chip.label}
            <X aria-hidden className="size-3" />
            <span className="sr-only">: remove this filter</span>
          </button>
        </li>
      ))}
      <li>
        <Button variant="ghost" size="sm" onClick={() => go(withoutFacets(state))}>
          Clear filters
        </Button>
      </li>
    </ul>
  );
}
