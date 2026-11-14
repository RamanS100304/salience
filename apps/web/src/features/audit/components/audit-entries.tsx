'use client';

import { ChevronDown, ChevronLeft, ChevronRight, ScrollText, Wrench } from 'lucide-react';
import Link from 'next/link';

import { useReaderTimeZone } from '@/components/layout/reader-time-zone';
import { EmptyState } from '@/components/shared/empty-state';
import { Button } from '@/components/ui/button';
import { ROLE_LABELS } from '@/features/analysis/notes';
import { formatNumber } from '@/lib/format';
import type { AuditEntry, AuditEntryPage } from '@/types/api';

import { NO_ACCOUNT_LABELS, type Segment, describeEntry } from '../describe';
import { type AuditState, auditHref, isFiltered, withChange, withoutFilters } from '../params';
import { clock, dayHeading, dayKey, fullMoment } from '../time';
import { useAuditNavigation } from './audit-transition';

/** Entries in order, under a heading for each local day. */
function byDay(entries: readonly AuditEntry[], timeZone: string) {
  const days: { key: string; heading: string; entries: AuditEntry[] }[] = [];
  for (const entry of entries) {
    const key = dayKey(entry.created_at, timeZone);
    const last = days.at(-1);
    if (last?.key === key) last.entries.push(entry);
    else days.push({ key, heading: dayHeading(entry.created_at, timeZone), entries: [entry] });
  }
  return days;
}

/**
 * The trail, newest first, a page at a time (ADR-082).
 *
 * Each entry is one sentence in plain words — who, what, and the record it
 * was about, linked where it can still be opened — with its time. What was
 * recorded exactly (the action's code, the account's address, the record's
 * id, the network address and device, the stored details) is folded under the
 * entry's own Technical details, a native `<details>` that opens without
 * JavaScript.
 */
export function AuditEntries({ state, page }: { state: AuditState; page: AuditEntryPage }) {
  // Times in the reader's zone (frontend invariant 18). The API drew the date
  // filter's days in the same zone and names it canonically (`Asia/Kolkata`
  // where the browser says `Asia/Calcutta`), so that name is the one shown.
  const zone = useReaderTimeZone();
  const zoneName = page.filters.timezone;
  const { meta } = page;

  if (meta.total_items === 0) return <NothingRecorded state={state} />;

  const first = (meta.page - 1) * meta.page_size + 1;
  const last = first + page.items.length - 1;

  return (
    <section aria-labelledby="audit-entries-heading" className="space-y-4">
      <h2 id="audit-entries-heading" className="text-muted-foreground text-sm" aria-live="polite">
        {page.items.length === 0 ? (
          <>
            {formatNumber(meta.total_items)} {meta.total_items === 1 ? 'entry' : 'entries'} · this
            page is past the last
          </>
        ) : (
          <>
            <span className="text-foreground font-medium">
              {formatNumber(meta.total_items)} {meta.total_items === 1 ? 'entry' : 'entries'}
            </span>
            {meta.total_pages > 1 ? ` · ${first}–${last}` : null} · newest first · times in{' '}
            {zoneName}
          </>
        )}
      </h2>

      {byDay(page.items, zone).map((day) => (
        <section key={day.key} aria-label={day.heading} className="space-y-2">
          <h3 className="text-muted-foreground text-xs font-medium uppercase tracking-wide">
            {day.heading}
          </h3>
          <ol className="border-border bg-surface/60 divide-border divide-y rounded-xl border">
            {day.entries.map((entry) => (
              <li key={entry.id}>
                <EntryRow entry={entry} zone={zone} zoneName={zoneName} />
              </li>
            ))}
          </ol>
        </section>
      ))}

      <Pagination state={state} page={meta.page} totalPages={meta.total_pages} />
    </section>
  );
}

function EntryRow({
  entry,
  zone,
  zoneName,
}: {
  entry: AuditEntry;
  zone: string;
  zoneName: string;
}) {
  const sentence = describeEntry(entry);
  return (
    <article className="grid grid-cols-[3.5rem_1fr] gap-x-3 px-4 py-3">
      <time
        dateTime={entry.created_at}
        className="text-muted-foreground pt-px text-xs tabular-nums"
      >
        {clock(entry.created_at, zone)}
      </time>
      <div className="min-w-0 space-y-1.5">
        <p className="text-sm leading-relaxed">
          <Sentence segments={sentence} />
        </p>
        <div className="text-muted-foreground flex flex-wrap items-baseline gap-x-2 text-xs">
          {entry.actor ? <span>{ROLE_LABELS[entry.actor.role]}</span> : null}
          <TechnicalDetails entry={entry} zone={zone} zoneName={zoneName} />
        </div>
      </div>
    </article>
  );
}

function Sentence({ segments }: { segments: readonly Segment[] }) {
  return segments.map((segment, index) => {
    switch (segment.kind) {
      case 'text':
        return <span key={index}>{segment.text}</span>;
      case 'name':
        return (
          <span key={index} className="font-medium">
            {segment.text}
          </span>
        );
      case 'link':
        return (
          <Link
            key={index}
            href={segment.href}
            className="text-primary font-medium underline-offset-4 hover:underline"
          >
            {segment.text}
          </Link>
        );
    }
  });
}

function TechnicalDetails({
  entry,
  zone,
  zoneName,
}: {
  entry: AuditEntry;
  zone: string;
  zoneName: string;
}) {
  const changes = Object.keys(entry.changes).length > 0 ? entry.changes : null;
  return (
    <details className="group min-w-0 flex-1">
      <summary className="text-muted-foreground hover:text-foreground focus-visible:ring-ring/50 inline-flex cursor-pointer list-none items-center gap-1.5 rounded text-xs transition-colors focus-visible:outline-none focus-visible:ring-2 [&::-webkit-details-marker]:hidden">
        <Wrench className="size-3" aria-hidden />
        Technical details
        <ChevronDown
          className="size-3 shrink-0 transition-transform group-open:rotate-180"
          aria-hidden
        />
      </summary>

      <dl className="border-border text-foreground mt-2 grid gap-x-6 gap-y-1.5 rounded-lg border px-3 py-2.5 text-xs sm:grid-cols-[9rem_1fr]">
        <dt className="text-muted-foreground">Recorded</dt>
        <dd>
          {fullMoment(entry.created_at, zone)}
          <span className="text-muted-foreground"> ({zoneName})</span>
        </dd>

        <dt className="text-muted-foreground">Action</dt>
        <dd className="font-mono">{entry.action}</dd>

        <dt className="text-muted-foreground">Account</dt>
        <dd className="break-all">
          {entry.actor ? (
            <>
              {entry.actor.email}
              <span className="text-muted-foreground"> · {ROLE_LABELS[entry.actor.role]}</span>
            </>
          ) : (
            `None (${NO_ACCOUNT_LABELS[entry.no_account ?? 'system'].toLowerCase()})`
          )}
        </dd>

        {entry.entity_type ? (
          <>
            <dt className="text-muted-foreground">Record</dt>
            <dd className="break-all font-mono">
              {entry.entity_type}
              {entry.entity_id ? ` ${entry.entity_id}` : null}
            </dd>
          </>
        ) : null}

        <dt className="text-muted-foreground">Network address</dt>
        <dd className="font-mono">{entry.ip_address ?? 'Not recorded'}</dd>

        <dt className="text-muted-foreground">Device</dt>
        <dd>{entry.user_agent ?? 'Not recorded'}</dd>

        {changes ? (
          <>
            <dt className="text-muted-foreground">Details recorded</dt>
            <dd className="min-w-0">
              <pre className="bg-muted/40 overflow-x-auto whitespace-pre-wrap break-all rounded px-2 py-1.5 font-mono text-[11px] leading-relaxed">
                {JSON.stringify(changes, null, 2)}
              </pre>
            </dd>
          </>
        ) : null}
      </dl>
    </details>
  );
}

function NothingRecorded({ state }: { state: AuditState }) {
  const { go } = useAuditNavigation();
  const filtered = isFiltered(state);
  return (
    <EmptyState
      icon={ScrollText}
      title={filtered ? 'No entries match' : 'Nothing has been recorded yet'}
      description={
        filtered
          ? 'Nothing in the audit log matches every one of these filters. Try removing one, or a wider range of days.'
          : 'Sign-ins, changes to people and conversations, analyses, notes and reports appear here as they happen.'
      }
      action={
        filtered ? (
          <Button variant="outline" onClick={() => go(withoutFilters(state))}>
            Clear filters
          </Button>
        ) : undefined
      }
    />
  );
}

/** Previous and Next as links: they work without JavaScript, and dim the page with it. */
function Pagination({
  state,
  page,
  totalPages,
}: {
  state: AuditState;
  page: number;
  totalPages: number;
}) {
  const { go } = useAuditNavigation();
  if (totalPages <= 1 && page <= 1) return null;
  const pastTheEnd = page > totalPages;
  const previous = withChange(state, { page: pastTheEnd ? Math.max(totalPages, 1) : page - 1 });
  const next = withChange(state, { page: page + 1 });

  return (
    <nav aria-label="Pages" className="flex items-center justify-between gap-3 pt-2">
      <PageLink disabled={page <= 1} href={auditHref(previous)} onGo={() => go(previous)}>
        <ChevronLeft aria-hidden />
        {pastTheEnd ? 'Last page' : 'Previous'}
      </PageLink>
      <p className="text-muted-foreground text-xs tabular-nums">
        Page {formatNumber(page)} of {formatNumber(Math.max(totalPages, 1))}
      </p>
      <PageLink disabled={page >= totalPages} href={auditHref(next)} onGo={() => go(next)}>
        Next
        <ChevronRight aria-hidden />
      </PageLink>
    </nav>
  );
}

function PageLink({
  disabled,
  href,
  onGo,
  children,
}: {
  disabled: boolean;
  href: string;
  onGo: () => void;
  children: React.ReactNode;
}) {
  if (disabled) {
    return (
      <Button variant="outline" size="sm" disabled>
        {children}
      </Button>
    );
  }
  return (
    <Button variant="outline" size="sm" asChild>
      <Link
        href={href}
        onClick={(event) => {
          // A new tab or window is the browser's to open.
          if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
          event.preventDefault();
          onGo();
        }}
      >
        {children}
      </Link>
    </Button>
  );
}
