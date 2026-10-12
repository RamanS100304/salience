'use client';

import { useQuery } from '@tanstack/react-query';
import { Search } from 'lucide-react';
import * as React from 'react';

import { useReaderTimeZone } from '@/components/layout/reader-time-zone';
import { Input } from '@/components/ui/input';
import { useDebouncedValue } from '@/hooks/use-debounced-value';
import { formatDate } from '@/lib/format';
import { queryKeys } from '@/lib/query/keys';
import { cn } from '@/lib/utils';

import { personConversations, searchPeople } from '../api';
import {
  REPORT_RANGES,
  type ReportDraft,
  type ReportRangeId,
  describeDates,
  personReportFor,
} from '../describe';

import { ReportDialog } from './report-dialog';

type Subject = 'range' | 'conversation';

/**
 * The New report dialog's choices: a person found by their code, then a recent
 * range or one of their conversations. Loaded only when New report is pressed.
 */
export function NewReportDialog({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const timeZone = useReaderTimeZone();
  const [search, setSearch] = React.useState('');
  const [person, setPerson] = React.useState<{ id: string; code: string } | null>(null);
  const [subject, setSubject] = React.useState<Subject>('range');
  const [rangeId, setRangeId] = React.useState<ReportRangeId>('90d');
  const [conversationId, setConversationId] = React.useState<string | null>(null);

  const draft: ReportDraft | null = !person
    ? null
    : subject === 'range'
      ? personReportFor(person.id, rangeId, timeZone)
      : conversationId
        ? { scope: 'SESSION', session_id: conversationId }
        : null;

  return (
    <ReportDialog
      open={open}
      onOpenChange={onOpenChange}
      title="New report"
      description="A PDF about one person: over a recent range, or one of their conversations."
      request={draft}
    >
      <PersonPicker
        search={search}
        onSearch={setSearch}
        selected={person}
        onSelect={(next) => {
          setPerson(next);
          setConversationId(null);
        }}
      />
      {person ? (
        <fieldset className="space-y-2">
          <legend className="mb-2 text-sm font-medium">About</legend>
          <ChoiceRow
            name="subject"
            value="range"
            checked={subject === 'range'}
            onChange={setSubject}
          >
            Everything over a date range
          </ChoiceRow>
          {subject === 'range' ? (
            <div className="ml-6 flex flex-wrap gap-2" role="radiogroup" aria-label="Date range">
              {REPORT_RANGES.map((range) => {
                const dates = personReportFor(person.id, range.id, timeZone);
                return (
                  <ChoicePill
                    key={range.id}
                    name="range"
                    value={range.id}
                    checked={rangeId === range.id}
                    onChange={setRangeId}
                    hint={describeDates(dates.start_date ?? '', dates.end_date ?? '')}
                  >
                    {range.label}
                  </ChoicePill>
                );
              })}
            </div>
          ) : null}
          <ChoiceRow
            name="subject"
            value="conversation"
            checked={subject === 'conversation'}
            onChange={setSubject}
          >
            One conversation, whole
          </ChoiceRow>
          {subject === 'conversation' ? (
            <ConversationPicker
              personId={person.id}
              timeZone={timeZone}
              selected={conversationId}
              onSelect={setConversationId}
            />
          ) : null}
        </fieldset>
      ) : null}
    </ReportDialog>
  );
}

function PersonPicker({
  search,
  onSearch,
  selected,
  onSelect,
}: {
  search: string;
  onSearch: (value: string) => void;
  selected: { id: string; code: string } | null;
  onSelect: (person: { id: string; code: string }) => void;
}) {
  // The list answers what was typed and nothing else: an empty box offers
  // no one. `typed` decides at once, so clearing the box empties the list on
  // that keystroke; `term`, debounced, decides what is asked of the API.
  const typed = search.trim();
  const term = useDebouncedValue(typed, 250);
  const people = useQuery({
    queryKey: queryKeys.reports.people(term),
    queryFn: ({ signal }) => searchPeople(term, signal),
    enabled: term !== '',
    // While the next term is on its way, keep the last answer on screen
    // rather than flash an empty list between keystrokes — filtered below to
    // what the box now says, so an earlier search never shows a stale match.
    placeholderData: (previous) => previous,
  });
  const needle = typed.toLocaleLowerCase();
  const matches = people.data
    ? people.isPlaceholderData
      ? people.data.items.filter((person) => person.code.toLocaleLowerCase().includes(needle))
      : people.data.items
    : [];

  let results: React.ReactNode;
  if (typed === '') {
    // Nothing typed: no list. A person already chosen stays visible, so the
    // choices below it still say whom they are about.
    results = selected ? (
      <ChoiceRow name="person" value={selected.id} checked onChange={() => undefined}>
        {selected.code}
      </ChoiceRow>
    ) : null;
  } else if (
    term === '' ||
    people.isPending ||
    (people.isPlaceholderData && matches.length === 0)
  ) {
    // Typed, and the debounced search has not answered yet.
    results = <p className="text-muted-foreground px-1 py-2 text-sm">Searching…</p>;
  } else if (people.isError) {
    results = (
      <p className="text-destructive px-1 py-2 text-sm">
        People could not be loaded.{' '}
        <button type="button" className="underline" onClick={() => void people.refetch()}>
          Try again
        </button>
      </p>
    );
  } else if (matches.length === 0) {
    // No options; one line, so a search that found nobody is not mistaken
    // for one that is still running.
    results = (
      <p className="text-muted-foreground px-1 py-2 text-sm">No one’s code matches “{term}”.</p>
    );
  } else {
    results = matches.map((person) => (
      <ChoiceRow
        key={person.id}
        name="person"
        value={person.id}
        checked={selected?.id === person.id}
        onChange={() => onSelect({ id: person.id, code: person.code })}
      >
        {person.code}
      </ChoiceRow>
    ));
  }

  return (
    <fieldset className="space-y-2">
      <legend className="mb-2 text-sm font-medium">Person</legend>
      <div className="relative">
        <Search
          className="text-muted-foreground pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2"
          aria-hidden
        />
        <Input
          value={search}
          onChange={(event) => onSearch(event.target.value)}
          placeholder="Search by code"
          aria-label="Search people by code"
          className="pl-9"
        />
      </div>
      {results ? (
        <div
          className="relative max-h-48 space-y-1 overflow-y-auto"
          aria-busy={typed !== '' && people.isFetching}
        >
          {results}
        </div>
      ) : null}
    </fieldset>
  );
}

function ConversationPicker({
  personId,
  timeZone,
  selected,
  onSelect,
}: {
  personId: string;
  timeZone: string;
  selected: string | null;
  onSelect: (id: string) => void;
}) {
  const conversations = useQuery({
    queryKey: queryKeys.reports.conversations(personId),
    queryFn: ({ signal }) => personConversations(personId, signal),
  });

  return (
    <div className="relative ml-6 max-h-48 space-y-1 overflow-y-auto">
      {conversations.isPending ? (
        <p className="text-muted-foreground py-2 text-sm">Loading conversations…</p>
      ) : conversations.isError ? (
        <p className="text-destructive py-2 text-sm">
          Their conversations could not be loaded.{' '}
          <button type="button" className="underline" onClick={() => void conversations.refetch()}>
            Try again
          </button>
        </p>
      ) : conversations.data.items.length === 0 ? (
        <p className="text-muted-foreground py-2 text-sm">This person has no conversations yet.</p>
      ) : (
        <div role="radiogroup" aria-label="Conversation" className="space-y-1">
          {conversations.data.items.map((conversation) => (
            <ChoiceRow
              key={conversation.id}
              name="conversation"
              value={conversation.id}
              checked={selected === conversation.id}
              onChange={() => onSelect(conversation.id)}
              hint={formatDate(conversation.started_at, timeZone)}
            >
              {conversation.title}
            </ChoiceRow>
          ))}
        </div>
      )}
    </div>
  );
}

/** A native radio, drawn as a row: arrow keys and screen readers work as they should. */
function ChoiceRow<T extends string>({
  name,
  value,
  checked,
  onChange,
  hint,
  children,
}: {
  name: string;
  value: T;
  checked: boolean;
  onChange: (value: T) => void;
  hint?: string;
  children: React.ReactNode;
}) {
  return (
    <label
      className={cn(
        'border-border flex cursor-pointer items-center gap-3 rounded-md border px-3 py-2 text-sm transition-colors',
        checked ? 'border-primary bg-primary/10' : 'hover:bg-accent',
      )}
    >
      <input
        type="radio"
        name={name}
        value={value}
        checked={checked}
        onChange={() => onChange(value)}
        className="accent-primary size-3.5"
      />
      <span className="min-w-0 flex-1 truncate">{children}</span>
      {hint ? <span className="text-muted-foreground shrink-0 text-xs">{hint}</span> : null}
    </label>
  );
}

function ChoicePill<T extends string>({
  name,
  value,
  checked,
  onChange,
  hint,
  children,
}: {
  name: string;
  value: T;
  checked: boolean;
  onChange: (value: T) => void;
  hint: string;
  children: React.ReactNode;
}) {
  return (
    <label
      className={cn(
        'border-border cursor-pointer rounded-md border px-3 py-1.5 text-sm transition-colors',
        // The radio itself is visually hidden, so the label carries its focus ring.
        'has-[:focus-visible]:ring-ring has-[:focus-visible]:ring-2',
        checked ? 'border-primary bg-primary/10' : 'hover:bg-accent',
      )}
    >
      <input
        type="radio"
        name={name}
        value={value}
        checked={checked}
        onChange={() => onChange(value)}
        className="sr-only"
      />
      <span className="block font-medium">{children}</span>
      <span className="text-muted-foreground block text-xs">{hint}</span>
    </label>
  );
}
