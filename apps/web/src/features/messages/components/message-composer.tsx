'use client';

import { Clock, Loader2, Lock, SendHorizontal } from 'lucide-react';
import * as React from 'react';

import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { Textarea } from '@/components/ui/textarea';
import { newIdempotencyKey } from '@/lib/api/idempotency';
import { fromLocalInputValue, isValidLocalInputValue } from '@/lib/datetime';
import { cn } from '@/lib/utils';
import type { ConversationSession, Speaker } from '@/types/api';

import { useAppendMessage } from '../hooks/use-transcript';
import { MAX_MESSAGE_LENGTH, SPEAKERS, SPEAKER_HINTS, SPEAKER_LABELS } from '../schemas';

/**
 * Add a turn to the conversation.
 *
 * ## The idempotency key
 *
 * One key is minted per **submission**, not per attempt and not per keystroke.
 * That single fact is what makes the optimistic row safe: if the response is
 * lost, the same key replayed returns the turn the first request created with a
 * 200 instead of appending it twice (ADR-027). A key minted inside a retry
 * would make every retry a fresh create and defeat the mechanism entirely.
 *
 * ## Why the time field is offered but hidden
 *
 * `sent_at` defaults to now, which is right for a conversation being recorded
 * live and wrong for one being typed up from notes — and every analytics bucket
 * in M6 reads `sent_at`. Putting it behind a toggle keeps the common case to one
 * field without making the uncommon one impossible.
 */
interface MessageComposerProps {
  session: ConversationSession;
  /** False for a Reviewer, whose every append would be refused with a 403. */
  canWrite: boolean;
  /**
   * Rendered beside the "this conversation is closed" notice, so the refusal
   * has a way out. Passed in as a node rather than a callback because reopening
   * belongs to the sessions feature, and a composer that imported it would tie
   * two features together for one button.
   */
  closedAction?: React.ReactNode;
}

export function MessageComposer({ session, canWrite, closedAction }: MessageComposerProps) {
  const append = useAppendMessage(session.id);

  const [content, setContent] = React.useState('');
  const [speaker, setSpeaker] = React.useState<Speaker>('SUBJECT');
  const [sentAt, setSentAt] = React.useState('');
  const [timing, setTiming] = React.useState(false);
  const textareaRef = React.useRef<HTMLTextAreaElement>(null);

  const isClosed = session.status === 'CLOSED';
  const trimmed = content.trim();
  const tooLong = trimmed.length > MAX_MESSAGE_LENGTH;
  const timeInvalid = !isValidLocalInputValue(sentAt);
  const canSend = trimmed !== '' && !tooLong && !timeInvalid && !append.isPending;

  // Grow with the content, up to a point. Past that it scrolls, because a
  // composer that can push the transcript off the screen is a worse editor than
  // one that scrolls.
  React.useEffect(() => {
    const element = textareaRef.current;
    if (!element) return;
    element.style.height = 'auto';
    element.style.height = `${Math.min(element.scrollHeight, 240)}px`;
  }, [content]);

  function submit() {
    if (!canSend) return;

    append.mutate({
      input: {
        content: trimmed,
        speaker,
        sent_at: timing ? fromLocalInputValue(sentAt) : null,
      },
      idempotencyKey: newIdempotencyKey(),
    });

    setContent('');
    textareaRef.current?.focus();
  }

  if (!canWrite) {
    return (
      <p className="border-border text-muted-foreground rounded-xl border border-dashed px-4 py-3 text-sm">
        Your role can read this transcript but not add to it. You can still add notes and tags to
        any message from the inspector.
      </p>
    );
  }

  if (isClosed) {
    return (
      <div className="border-border bg-surface/60 flex flex-wrap items-center justify-between gap-3 rounded-xl border px-4 py-3">
        <p className="text-muted-foreground flex items-center gap-2 text-sm">
          <Lock className="size-4 shrink-0" aria-hidden />
          This conversation is closed, so its figures are final. Reopen it to add messages.
        </p>
        {/* The action gets its own slot rather than sitting beside the notice as
            a bare sibling. It is a node handed in from a page that knows nothing
            about this layout, so giving it a container is what keeps it from
            being stretched or shrunk by the row it lands in — and, incidentally,
            keeps it out of a reconciled children array, where React asks a
            foreign element for a key it has no way to carry. */}
        {closedAction ? <div className="shrink-0">{closedAction}</div> : null}
      </div>
    );
  }

  return (
    <div className="border-border bg-surface/40 space-y-3 rounded-xl border p-3">
      <div>
        <Label htmlFor="composer-content" className="sr-only">
          New message
        </Label>
        <Textarea
          id="composer-content"
          ref={textareaRef}
          value={content}
          onChange={(event) => setContent(event.target.value)}
          onKeyDown={(event) => {
            // Enter sends, Shift+Enter breaks the line. A transcript is typed
            // turn by turn, so sending is by far the more common intent.
            if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault();
              submit();
            }
          }}
          rows={2}
          placeholder="Type the next turn. Enter sends, Shift + Enter starts a new line."
          aria-invalid={tooLong ? true : undefined}
          aria-describedby="composer-help"
          className="resize-none border-0 bg-transparent px-1 focus-visible:ring-0"
        />
      </div>

      {timing ? (
        <div className="flex flex-wrap items-center gap-2">
          <Label htmlFor="composer-sent-at" className="text-muted-foreground text-xs">
            Sent at
          </Label>
          <Input
            id="composer-sent-at"
            type="datetime-local"
            value={sentAt}
            onChange={(event) => setSentAt(event.target.value)}
            aria-invalid={timeInvalid ? true : undefined}
            className="h-8 w-56 text-xs"
          />
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={() => {
              setTiming(false);
              setSentAt('');
            }}
          >
            Use now
          </Button>
        </div>
      ) : null}

      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Select value={speaker} onValueChange={(value) => setSpeaker(value as Speaker)}>
            <SelectTrigger className="h-8 w-40 text-xs" aria-label="Speaker">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {SPEAKERS.map((option) => (
                <SelectItem key={option} value={option}>
                  {SPEAKER_LABELS[option]}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>

          {!timing ? (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={() => setTiming(true)}
              className="text-muted-foreground"
            >
              <Clock aria-hidden />
              Set time
            </Button>
          ) : null}
        </div>

        <div className="flex items-center gap-3">
          <span
            className={cn(
              'text-xs tabular-nums',
              tooLong ? 'text-destructive' : 'text-muted-foreground/60',
            )}
          >
            {/* Only shown when it is close to mattering; a counter on an empty
                box is noise. */}
            {trimmed.length > MAX_MESSAGE_LENGTH * 0.9
              ? `${trimmed.length.toLocaleString()} / ${MAX_MESSAGE_LENGTH.toLocaleString()}`
              : null}
          </span>

          <Button type="button" size="sm" onClick={submit} disabled={!canSend}>
            {append.isPending ? (
              <Loader2 className="animate-spin" aria-hidden />
            ) : (
              <SendHorizontal aria-hidden />
            )}
            Send
          </Button>
        </div>
      </div>

      <p id="composer-help" className="text-muted-foreground/70 px-1 text-xs">
        {SPEAKER_HINTS[speaker]}
      </p>
    </div>
  );
}
