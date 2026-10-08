'use client';

import { History, MoreHorizontal, Pencil, Trash2 } from 'lucide-react';
import * as React from 'react';

import { ConfirmDialog } from '@/components/shared/confirm-dialog';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { useReaderTimeZone } from '@/components/layout/reader-time-zone';
import { formatDateTime } from '@/lib/format';
import { cn } from '@/lib/utils';
import type { ReviewerNote } from '@/types/api';

import { useDeleteNote, useUpdateNote } from '../hooks/use-notes';
import { ROLE_LABELS, editedByAnother, isEdited } from '../notes';
import { ConflictNotice, NoteEditor } from './note-editor';
import { NoteRevisions } from './note-revisions';

/**
 * One reviewer note.
 *
 * Shows who wrote it, when, and — when it has been edited — that fact, and who
 * made the edit if that was not the author (only an administrator can). A note
 * that reads as one reviewer's judgement but was reworded by someone else would
 * misattribute what the reviewer thought, so that line is never omitted.
 *
 * ## Editing and clashes
 *
 * The editor remembers the revision it started from. If the thread is re-read
 * and the note is now at a later one, somebody saved in between: the editor
 * keeps the person's text, shows the version that landed, and saving then goes
 * against the *new* revision — an informed overwrite, not a silent one.
 */
export function NoteItem({
  note,
  messageId,
  canManage,
}: {
  note: ReviewerNote;
  messageId: string;
  /** Author or moderator. When false the menu is not drawn at all (invariant 10). */
  canManage: boolean;
}) {
  const timeZone = useReaderTimeZone();
  const [editing, setEditing] = React.useState(false);
  const [startedAt, setStartedAt] = React.useState(note.revision);
  const [confirming, setConfirming] = React.useState(false);
  const [showHistory, setShowHistory] = React.useState(false);

  const update = useUpdateNote(messageId);
  const remove = useDeleteNote(messageId);
  const historyId = React.useId();

  const otherEditor = editedByAnother(note);
  const moved = editing && note.revision !== startedAt;

  function startEditing() {
    update.reset();
    setStartedAt(note.revision);
    setEditing(true);
  }

  async function save(body: string) {
    try {
      await update.mutateAsync({ noteId: note.id, body, revision: note.revision });
      setEditing(false);
    } catch {
      // A clash keeps the editor open (the notice explains it); every other
      // failure was already reported by the mutation. Either way the draft stays.
    }
  }

  return (
    <li className="border-border bg-surface/40 space-y-2.5 rounded-lg border px-3 py-3">
      <div className="flex items-start gap-2">
        <div className="min-w-0 flex-1">
          <p className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-sm">
            <span className="font-medium">{note.author.full_name}</span>
            <Badge variant="outline" className="px-1.5 py-0 text-[10px]">
              {ROLE_LABELS[note.author.role]}
            </Badge>
          </p>
          <p className="text-muted-foreground flex flex-wrap items-center gap-x-2 text-xs">
            <time dateTime={note.created_at}>{formatDateTime(note.created_at, timeZone)}</time>
            {isEdited(note) && note.edited_at ? (
              <span title={formatDateTime(note.edited_at, timeZone)}>
                edited {formatDateTime(note.edited_at, timeZone)}
              </span>
            ) : null}
          </p>
        </div>

        {canManage && !editing ? (
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button
                variant="ghost"
                size="icon"
                className="-mr-1 -mt-1 size-8"
                aria-label={`Actions for the note by ${note.author.full_name}`}
              >
                <MoreHorizontal aria-hidden />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuItem onSelect={startEditing}>
                <Pencil aria-hidden />
                Edit
              </DropdownMenuItem>
              <DropdownMenuItem
                onSelect={() => setConfirming(true)}
                className="text-destructive focus:text-destructive"
              >
                <Trash2 aria-hidden />
                Delete
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        ) : null}
      </div>

      {editing ? (
        <NoteEditor
          id={`edit-note-${note.id}`}
          label="Edit note"
          initialValue={note.body}
          submitLabel="Save changes"
          pending={update.isPending}
          requireChange={!moved}
          autoFocus
          onSubmit={save}
          onCancel={() => {
            update.reset();
            setEditing(false);
          }}
          notice={
            moved ? (
              <ConflictNotice editor={note.edited_by?.full_name ?? null} latestBody={note.body} />
            ) : null
          }
        />
      ) : (
        <p className="whitespace-pre-wrap break-words text-sm leading-relaxed">{note.body}</p>
      )}

      {otherEditor ? (
        <p className="text-muted-foreground text-xs">
          Edited by{' '}
          <span className="text-foreground font-medium">
            {otherEditor.full_name} ({ROLE_LABELS[otherEditor.role]})
          </span>
          , not the author.
        </p>
      ) : null}

      {isEdited(note) && !editing ? (
        <div className="space-y-2">
          <button
            type="button"
            aria-expanded={showHistory}
            aria-controls={historyId}
            onClick={() => setShowHistory((value) => !value)}
            className={cn(
              'text-muted-foreground hover:text-foreground focus-visible:ring-ring/50 inline-flex items-center gap-1.5 rounded text-xs transition-colors focus-visible:outline-none focus-visible:ring-2',
            )}
          >
            <History className="size-3.5" aria-hidden />
            {showHistory ? 'Hide earlier versions' : 'Show earlier versions'}
          </button>
          {showHistory ? (
            <div id={historyId}>
              <NoteRevisions noteId={note.id} />
            </div>
          ) : null}
        </div>
      ) : null}

      <ConfirmDialog
        open={confirming}
        onOpenChange={setConfirming}
        title="Delete this note?"
        description="The note disappears from the thread. Its earlier versions and the audit record of it are kept."
        confirmLabel="Delete note"
        onConfirm={() => remove.mutateAsync(note.id)}
      />
    </li>
  );
}
