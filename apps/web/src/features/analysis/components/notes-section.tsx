'use client';

import { ChevronDown, Loader2, MessageSquareText, NotebookPen } from 'lucide-react';
import * as React from 'react';

import { ErrorState } from '@/components/shared/error-state';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import type { TranscriptMessage } from '@/types/api';

import { useAnalysis } from '../context';
import { useCreateNote, useNotes } from '../hooks/use-notes';
import { canManageNote } from '../notes';
import { NoteEditor } from './note-editor';
import { NoteItem } from './note-item';

/**
 * Reviewer notes on one turn.
 *
 * Every role may write them, on an open conversation or a closed one: notes
 * record what a person thought, and closing a conversation freezes its metrics,
 * not the discussion of it (ADR-044). The composer is drawn only for someone with
 * `note:write` — which today is everyone — rather than disabled, so a role that
 * loses it later loses the control, not just the ability to use it.
 *
 * All four list states are here: skeleton, error, empty, populated.
 */
export function NotesSection({ message }: { message: TranscriptMessage }) {
  const { sessionId, viewer } = useAnalysis();
  const thread = useNotes(sessionId, message.id);
  const create = useCreateNote(message.id);
  const canWrite = viewer.permissions.includes('note:write');
  const headingId = React.useId();

  // The editor is keyed so it resets after a note is added.
  const [composerKey, setComposerKey] = React.useState(0);

  async function add(body: string) {
    try {
      await create.mutateAsync(body);
      setComposerKey((key) => key + 1);
    } catch {
      // Reported by the mutation; the draft stays in the box for another try.
    }
  }

  const expected = Math.min(message.note_count ?? 0, 3);

  return (
    <section aria-labelledby={headingId} className="space-y-3">
      <h3 id={headingId} className="flex items-center gap-2 text-sm font-medium">
        <MessageSquareText className="text-muted-foreground size-4" aria-hidden />
        Reviewer notes
        {thread.total !== null ? (
          <span className="text-muted-foreground text-xs font-normal tabular-nums">
            {thread.total}
          </span>
        ) : null}
      </h3>

      {thread.isPending ? (
        <div className="space-y-2" aria-busy="true" aria-label="Loading notes">
          {Array.from({ length: Math.max(1, expected) }, (_, index) => (
            <Skeleton key={index} className="h-20 rounded-lg" />
          ))}
        </div>
      ) : thread.isError && thread.notes.length === 0 ? (
        <ErrorState
          variant="bare"
          title="The notes could not be loaded"
          error={thread.error}
          className="py-6"
          action={
            <Button variant="outline" size="sm" onClick={() => void thread.refetch()}>
              Try again
            </Button>
          }
        />
      ) : thread.notes.length === 0 ? (
        <p className="border-border text-muted-foreground flex items-center gap-2 rounded-lg border border-dashed px-4 py-3 text-sm">
          <NotebookPen className="size-4 shrink-0" aria-hidden />
          No notes on this message yet.
        </p>
      ) : (
        <>
          <ul className="space-y-2">
            {thread.notes.map((note) => (
              <NoteItem
                key={note.id}
                note={note}
                messageId={message.id}
                canManage={canManageNote(note, viewer)}
              />
            ))}
          </ul>

          {thread.hasNextPage ? (
            <Button
              variant="outline"
              size="sm"
              onClick={() => void thread.fetchNextPage()}
              disabled={thread.isFetchingNextPage}
            >
              {thread.isFetchingNextPage ? (
                <Loader2 className="animate-spin" aria-hidden />
              ) : (
                <ChevronDown aria-hidden />
              )}
              Load more notes
            </Button>
          ) : null}
        </>
      )}

      {canWrite ? (
        <NoteEditor
          key={composerKey}
          id={`new-note-${message.id}`}
          label="Add a note"
          submitLabel="Add note"
          placeholder="What should the next reader know about this turn?"
          pending={create.isPending}
          onSubmit={add}
        />
      ) : (
        <p className="text-muted-foreground text-sm">Your role can read notes but not add them.</p>
      )}
    </section>
  );
}
