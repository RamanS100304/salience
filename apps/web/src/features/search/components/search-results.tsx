'use client';

import { ChevronLeft, ChevronRight, CircleHelp, MessageSquareText, SearchX } from 'lucide-react';
import Link from 'next/link';

import { useReaderTimeZone } from '@/components/layout/reader-time-zone';
import { EmotionChip } from '@/components/shared/emotion-chip';
import { EmptyState } from '@/components/shared/empty-state';
import { RiskBadge } from '@/components/shared/risk-badge';
import { SPEAKER_LABELS } from '@/components/shared/speaker-badge';
import { TagChip } from '@/components/shared/tag-chip';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { certainty } from '@/features/analysis/certainty';
import { formatDateTime, formatNumber } from '@/lib/format';
import { cn } from '@/lib/utils';
import type { MessageHit, MessageSearchResults, RiskLevel } from '@/types/api';

import {
  type SearchState,
  activeFacetCount,
  messageHref,
  withChange,
  withoutFacets,
} from '../params';
import { Snippet } from './snippet';
import { useSearchNavigation } from './search-transition';

/** The stripe down a result's edge, as on a transcript row. */
const RISK_STRIPE: Record<RiskLevel, string> = {
  High: 'bg-risk-high',
  Medium: 'bg-risk-medium',
  Low: 'bg-risk-low',
};

/**
 * What a search found: how many, then each message as it reads in its
 * conversation (M8).
 *
 * A result says who said it, in which conversation and when, then the text
 * around what matched, then the clinical facts — the rating as a word,
 * "Uncertain" where the model was unsure (ADR-063), the emotion, whether a
 * high-risk message is still awaiting review, its notes and tags. No
 * confidence percentage. The whole card opens the conversation at the message.
 */
export function SearchResults({
  state,
  results,
}: {
  state: SearchState;
  results: MessageSearchResults;
}) {
  const { meta } = results;

  if (meta.total_items === 0) return <NoMatches state={state} />;

  const first = (meta.page - 1) * meta.page_size + 1;
  const last = first + results.items.length - 1;

  return (
    <section aria-labelledby="search-results-heading" className="space-y-3">
      <h2 id="search-results-heading" className="text-muted-foreground text-sm" aria-live="polite">
        {results.items.length === 0 ? (
          <>
            {formatNumber(meta.total_items)} {meta.total_items === 1 ? 'message' : 'messages'} ·
            this page is past the last
          </>
        ) : (
          <>
            <span className="text-foreground font-medium">
              {formatNumber(meta.total_items)} {meta.total_items === 1 ? 'message' : 'messages'}
            </span>
            {meta.total_pages > 1 ? ` · ${first}–${last}` : null}
            {results.search.sort === 'relevance' ? ' · best match first' : null}
            {results.search.sort === 'oldest' ? ' · oldest first' : null}
            {results.search.sort === 'newest' ? ' · newest first' : null}
          </>
        )}
      </h2>

      {results.items.length > 0 ? (
        <ol className="space-y-2">
          {results.items.map((hit) => (
            <li key={hit.message_id}>
              <SearchHit hit={hit} threshold={results.high_risk_threshold} />
            </li>
          ))}
        </ol>
      ) : null}

      <Pagination state={state} page={meta.page} totalPages={meta.total_pages} />
    </section>
  );
}

function SearchHit({ hit, threshold }: { hit: MessageHit; threshold: number }) {
  const zone = useReaderTimeZone();
  const analysis = hit.analysis;
  const uncertain = analysis ? certainty(analysis, threshold).riskUncertain : false;
  const awaiting =
    analysis !== null && analysis.risk_level === 'High' && !uncertain && hit.note_count === 0;

  return (
    <Link
      href={messageHref(hit)}
      className="border-border bg-surface/60 hover:bg-surface-elevated/80 focus-visible:ring-ring/50 relative block overflow-hidden rounded-xl border py-3 pl-5 pr-4 transition-colors focus-visible:outline-none focus-visible:ring-2"
    >
      {analysis ? (
        <span
          aria-hidden
          className={cn(
            'absolute inset-y-2 left-1.5 w-[3px] rounded-full',
            RISK_STRIPE[analysis.risk_level],
          )}
        />
      ) : null}

      <p className="text-muted-foreground flex flex-wrap items-center gap-x-1.5 text-xs">
        <span className="text-foreground font-medium">{hit.person_code}</span>
        <span aria-hidden>·</span>
        <span className="max-w-[16rem] truncate">{hit.session_title}</span>
        <span aria-hidden>·</span>
        <span>
          {SPEAKER_LABELS[hit.speaker]}, message {hit.sequence_no}
        </span>
        <span aria-hidden>·</span>
        <time dateTime={hit.sent_at}>{formatDateTime(hit.sent_at, zone)}</time>
      </p>

      <Snippet parts={hit.snippet} className="mt-1.5" />

      {analysis || hit.note_count > 0 || hit.tags.length > 0 ? (
        <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
          {analysis ? (
            <>
              <RiskBadge level={analysis.risk_level} size="sm" />
              {uncertain ? (
                <span
                  className="text-risk-medium inline-flex items-center gap-1 text-[11px] font-medium"
                  title="The model was not sure of this rating. Read the message carefully."
                >
                  <CircleHelp className="size-3" aria-hidden />
                  Uncertain
                </span>
              ) : null}
              <EmotionChip emotion={analysis.primary_emotion} size="sm" />
            </>
          ) : null}
          {awaiting ? (
            <Badge variant="danger" className="px-1.5 py-0.5 text-[11px]">
              Awaiting review
            </Badge>
          ) : null}
          {hit.note_count > 0 ? (
            <span className="text-muted-foreground inline-flex items-center gap-1 text-[11px]">
              <MessageSquareText className="size-3" aria-hidden />
              {hit.note_count === 1 ? '1 note' : `${hit.note_count} notes`}
            </span>
          ) : null}
          {hit.tags.map((tag) => (
            <TagChip key={tag.name} name={tag.name} color={tag.color} size="sm" />
          ))}
        </div>
      ) : null}
    </Link>
  );
}

function NoMatches({ state }: { state: SearchState }) {
  const { go } = useSearchNavigation();
  const filtered = activeFacetCount(state) > 0;
  return (
    <EmptyState
      icon={SearchX}
      title="No messages match"
      description={
        filtered && state.q
          ? 'Nothing you can read has these words under these filters. Try fewer filters, or other words.'
          : filtered
            ? 'Nothing you can read matches every one of these filters. Try removing one.'
            : 'Nothing you can read has these words. Try another form of the word, or part of it.'
      }
      action={
        filtered ? (
          <Button variant="outline" onClick={() => go(withoutFacets(state))}>
            Clear filters
          </Button>
        ) : undefined
      }
    />
  );
}

function Pagination({
  state,
  page,
  totalPages,
}: {
  state: SearchState;
  page: number;
  totalPages: number;
}) {
  const { go } = useSearchNavigation();
  if (totalPages <= 1 && page <= 1) return null;
  const pastTheEnd = page > totalPages;
  return (
    <nav aria-label="Pages" className="flex items-center justify-between gap-3 pt-2">
      <Button
        variant="outline"
        size="sm"
        disabled={page <= 1}
        onClick={() =>
          go(withChange(state, { page: pastTheEnd ? Math.max(totalPages, 1) : page - 1 }))
        }
      >
        <ChevronLeft aria-hidden />
        {pastTheEnd ? 'Last page' : 'Previous'}
      </Button>
      <p className="text-muted-foreground text-xs tabular-nums">
        Page {formatNumber(page)} of {formatNumber(Math.max(totalPages, 1))}
      </p>
      <Button
        variant="outline"
        size="sm"
        disabled={page >= totalPages}
        onClick={() => go(withChange(state, { page: page + 1 }))}
      >
        Next
        <ChevronRight aria-hidden />
      </Button>
    </nav>
  );
}
