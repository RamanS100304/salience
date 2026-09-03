'use client';

import { Loader2, MoreHorizontal, Pencil, Trash2 } from 'lucide-react';
import * as React from 'react';

import { ConfirmDialog } from '@/components/shared/confirm-dialog';
import { Button } from '@/components/ui/button';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { formatDateTime } from '@/lib/format';
import { cn } from '@/lib/utils';
import type { Message } from '@/types/api';

import { isOptimistic } from '../api';
import { useDeleteMessage } from '../hooks/use-transcript';
import { MessageEditDialog } from './message-edit-dialog';
import { SPEAKER_RAIL, SpeakerBadge } from './speaker-badge';

/**
 * One turn.
 *
 * A full-width row with a speaker rail rather than left/right chat bubbles.
 * Chat bubbles are the wrong shape for this product: a transcript here is read
 * for analysis, alternating alignment halves the line length for no gain, and
 * M5 hangs an explainability panel and per-word highlights off this same row.
 * A uniform row is the substrate that supports that; a bubble is not.
 *
 * The sequence number is shown because it is the transcript's stable identity.
 * A report generated in October refers to "turn 12", and being able to find turn
 * 12 on the screen is what makes that report checkable.
 */
interface MessageBubbleProps {
  message: Message;
  sessionId: string;
  canWrite: boolean;
}

export function MessageBubble({ message, sessionId, canWrite }: MessageBubbleProps) {
  const [editing, setEditing] = React.useState(false);
  const [confirming, setConfirming] = React.useState(false);
  const remove = useDeleteMessage(sessionId);

  const pending = isOptimistic(message);

  return (
    <li
      className={cn(
        'group relative flex gap-4 rounded-lg px-3 py-3 transition-colors',
        'hover:bg-accent/30',
        pending && 'opacity-60',
      )}
      aria-busy={pending || undefined}
    >
      <span
        className={cn('w-0.5 shrink-0 rounded-full', SPEAKER_RAIL[message.speaker])}
        aria-hidden
      />

      <div className="min-w-0 flex-1 space-y-1.5">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-muted-foreground font-mono text-xs tabular-nums">
            {pending ? '···' : message.sequence_no}
          </span>
          <SpeakerBadge speaker={message.speaker} />
          <time
            dateTime={message.sent_at}
            className="text-muted-foreground text-xs"
            title={formatDateTime(message.sent_at)}
          >
            {formatDateTime(message.sent_at)}
          </time>

          {pending ? (
            <span className="text-muted-foreground inline-flex items-center gap-1.5 text-xs">
              <Loader2 className="size-3 animate-spin" aria-hidden />
              Sending
            </span>
          ) : null}
        </div>

        <p className="whitespace-pre-wrap break-words text-sm leading-relaxed">{message.content}</p>
      </div>

      {canWrite && !pending ? (
        <div className="opacity-0 transition-opacity focus-within:opacity-100 group-hover:opacity-100">
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button
                variant="ghost"
                size="icon"
                className="size-8"
                aria-label={`Actions for turn ${message.sequence_no}`}
              >
                <MoreHorizontal aria-hidden />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuItem onSelect={() => setEditing(true)}>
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
        </div>
      ) : null}

      {editing ? (
        <MessageEditDialog
          open={editing}
          onOpenChange={setEditing}
          sessionId={sessionId}
          message={message}
        />
      ) : null}

      <ConfirmDialog
        open={confirming}
        onOpenChange={setConfirming}
        title={`Delete turn ${message.sequence_no}?`}
        description={
          <>
            The turn is archived rather than destroyed, and its position is never reissued — turn{' '}
            {message.sequence_no} will not come to mean something else later, so an earlier report
            and a later one cannot disagree about what it was.
          </>
        }
        confirmLabel="Delete turn"
        onConfirm={() => remove.mutateAsync(message.id)}
      />
    </li>
  );
}
