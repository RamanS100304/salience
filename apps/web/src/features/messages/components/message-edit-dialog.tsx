'use client';

import { zodResolver } from '@hookform/resolvers/zod';
import { Loader2 } from 'lucide-react';
import * as React from 'react';
import { useForm } from 'react-hook-form';

import { Field } from '@/components/shared/field';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { Textarea } from '@/components/ui/textarea';
import { fromLocalInputValue, toLocalInputValue } from '@/lib/datetime';
import type { Message, MessageUpdate } from '@/types/api';

import { useUpdateMessage } from '../hooks/use-transcript';
import {
  MAX_MESSAGE_LENGTH,
  SPEAKERS,
  SPEAKER_HINTS,
  SPEAKER_LABELS,
  type MessageFormValues,
  messageFormSchema,
} from '../schemas';

/**
 * Correct a turn.
 *
 * Content, speaker and time — and deliberately not position. A message's place
 * in the transcript is immutable: reordering would invalidate every prediction,
 * note and report that refers to a position, and the API rejects the attempt
 * with a validation error rather than ignoring the field. The dialog simply
 * does not offer it.
 */
interface MessageEditDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  sessionId: string;
  message: Message;
}

export function MessageEditDialog({
  open,
  onOpenChange,
  sessionId,
  message,
}: MessageEditDialogProps) {
  const update = useUpdateMessage(sessionId);

  const initial = React.useMemo<MessageFormValues>(
    () => ({
      content: message.content,
      speaker: message.speaker,
      sentAt: toLocalInputValue(message.sent_at),
    }),
    [message],
  );

  const {
    register,
    handleSubmit,
    reset,
    setValue,
    watch,
    formState: { errors, isSubmitting },
  } = useForm<MessageFormValues>({
    resolver: zodResolver(messageFormSchema),
    defaultValues: initial,
  });

  React.useEffect(() => {
    if (open) reset(initial);
  }, [open, initial, reset]);

  const speaker = watch('speaker');

  async function onSubmit(values: MessageFormValues) {
    const unchanged =
      values.content === initial.content &&
      values.speaker === initial.speaker &&
      values.sentAt === initial.sentAt;

    // Saving a form nobody changed must not be a write. The API stamps
    // `updated_at` on any PATCH, and the analysis workspace reads that stamp as
    // "the text changed after it was analysed" — so a no-op save would flag a
    // turn's explanation as stale when nothing about it is.
    if (unchanged) {
      onOpenChange(false);
      return;
    }

    const patch: MessageUpdate = {
      content: values.content,
      speaker: values.speaker,
      // The turn already has a time; an emptied field means "leave it", not
      // "clear it", because a turn with no time cannot be placed on a timeline.
      // An untouched field keeps the stored value: the form holds it to the
      // minute, and converting it back would quietly drop the seconds.
      sent_at:
        values.sentAt === initial.sentAt
          ? message.sent_at
          : (fromLocalInputValue(values.sentAt) ?? message.sent_at),
    };

    await update.mutateAsync(
      { messageId: message.id, patch },
      { onSuccess: () => onOpenChange(false) },
    );
  }

  const pending = isSubmitting || update.isPending;

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!pending) onOpenChange(next);
      }}
    >
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Edit message {message.sequence_no}</DialogTitle>
          <DialogDescription>
            A message&rsquo;s position in the transcript is fixed. Everything a later report might
            quote about it — what was said, by whom, and when — can be corrected.
          </DialogDescription>
        </DialogHeader>

        <form
          onSubmit={(event) => {
            void handleSubmit(onSubmit)(event);
          }}
          noValidate
        >
          <div className="space-y-5 px-6">
            <Field name="content" label="Message" error={errors.content?.message}>
              {(props) => (
                <Textarea
                  {...props}
                  {...register('content')}
                  rows={5}
                  maxLength={MAX_MESSAGE_LENGTH}
                />
              )}
            </Field>

            <div className="grid gap-5 sm:grid-cols-2">
              <Field
                name="speaker"
                label="Speaker"
                error={errors.speaker?.message}
                hint={SPEAKER_HINTS[speaker]}
              >
                {(props) => (
                  <Select
                    value={speaker}
                    onValueChange={(value) =>
                      setValue('speaker', value as MessageFormValues['speaker'], {
                        shouldDirty: true,
                      })
                    }
                  >
                    <SelectTrigger id={props.id} aria-describedby={props['aria-describedby']}>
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
                )}
              </Field>

              <Field name="sentAt" label="Sent" error={errors.sentAt?.message}>
                {(props) => <Input {...props} {...register('sentAt')} type="datetime-local" />}
              </Field>
            </div>
          </div>

          <DialogFooter className="pt-6">
            <Button
              type="button"
              variant="outline"
              onClick={() => onOpenChange(false)}
              disabled={pending}
            >
              Cancel
            </Button>
            <Button type="submit" disabled={pending} aria-busy={pending}>
              {pending ? <Loader2 className="animate-spin" aria-hidden /> : null}
              Save message
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
