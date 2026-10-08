'use client';

import { Loader2 } from 'lucide-react';

import { ErrorState } from '@/components/shared/error-state';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import { useReaderTimeZone } from '@/components/layout/reader-time-zone';
import { formatDateTime } from '@/lib/format';

import { useNoteRevisions } from '../hooks/use-notes';
import { ROLE_LABELS } from '../notes';

/**
 * A note's earlier versions.
 *
 * Every edit keeps the text it replaced (ADR-044), so a note that was softened
 * or corrected is still auditable: who wrote each version, when it was written
 * and when it was superseded. Mounted only when the disclosure is open, which is
 * also when it fetches.
 */
export function NoteRevisions({ noteId }: { noteId: string }) {
  const timeZone = useReaderTimeZone();
  const history = useNoteRevisions(noteId, true);

  if (history.isPending) {
    return (
      <div className="space-y-2" aria-busy="true" aria-label="Loading earlier versions">
        <Skeleton className="h-12 rounded-md" />
        <Skeleton className="h-12 rounded-md" />
      </div>
    );
  }

  if (history.isError) {
    return (
      <ErrorState
        variant="bare"
        title="The earlier versions could not be loaded"
        error={history.error}
        className="py-4"
        action={
          <Button variant="outline" size="sm" onClick={() => void history.refetch()}>
            Try again
          </Button>
        }
      />
    );
  }

  if (history.revisions.length === 0) {
    return <p className="text-muted-foreground text-xs">There are no earlier versions.</p>;
  }

  return (
    <div className="space-y-2">
      <ol className="space-y-2">
        {history.revisions.map((revision) => (
          <li
            key={revision.revision}
            className="border-border bg-surface/30 space-y-1 rounded-md border px-3 py-2"
          >
            <p className="text-muted-foreground flex flex-wrap items-center gap-x-2 text-[11px]">
              <span className="text-foreground font-medium">Version {revision.revision}</span>
              <span>
                {revision.written_by.full_name} ({ROLE_LABELS[revision.written_by.role]})
              </span>
              <span>written {formatDateTime(revision.written_at, timeZone)}</span>
              <span>replaced {formatDateTime(revision.superseded_at, timeZone)}</span>
            </p>
            <p className="whitespace-pre-wrap break-words text-sm leading-relaxed">
              {revision.body}
            </p>
          </li>
        ))}
      </ol>
      {history.hasNextPage ? (
        <Button
          variant="outline"
          size="sm"
          onClick={() => void history.fetchNextPage()}
          disabled={history.isFetchingNextPage}
        >
          {history.isFetchingNextPage ? <Loader2 className="animate-spin" aria-hidden /> : null}
          Show more
        </Button>
      ) : null}
    </div>
  );
}
