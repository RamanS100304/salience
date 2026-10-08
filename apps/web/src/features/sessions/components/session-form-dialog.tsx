'use client';

import { zodResolver } from '@hookform/resolvers/zod';
import { AlertTriangle, Loader2 } from 'lucide-react';
import * as React from 'react';
import { useForm } from 'react-hook-form';

import { Field } from '@/components/shared/field';
import { Alert, AlertDescription } from '@/components/ui/alert';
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
import { notify } from '@/lib/toast';
import type { ConversationSession } from '@/types/api';

import { createSessionAction, updateSessionAction } from '../actions';
import {
  MAX_SESSION_TITLE_LENGTH,
  SESSION_CHANNELS,
  SESSION_CHANNEL_HINTS,
  SESSION_CHANNEL_LABELS,
  SESSION_STATUSES,
  SESSION_STATUS_HINTS,
  SESSION_STATUS_LABELS,
  type SessionFormValues,
  emptySessionForm,
  fromConversationSession,
  sessionFormSchema,
} from '../schemas';

/**
 * Create and edit a conversation.
 *
 * The two time fields are the part worth explaining. `started_at` is the
 * conversation's own clock, not the row's creation time — an intake call from
 * March that is typed up in September is a March conversation, and every
 * analytics bucket in M6 reads `started_at` and `sent_at` rather than
 * `created_at` precisely so that is true. Leaving the field blank on a new
 * conversation means "now", which is the right default for one being recorded
 * live and the wrong one for an import, so the field is offered rather than
 * hidden.
 */
interface SessionFormDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  personId: string;
  /** Absent for a create. */
  session?: ConversationSession;
  onSaved?: (session: ConversationSession) => void;
}

export function SessionFormDialog({
  open,
  onOpenChange,
  personId,
  session,
  onSaved,
}: SessionFormDialogProps) {
  const isEdit = session !== undefined;
  const [formError, setFormError] = React.useState<string | null>(null);

  const initial = React.useMemo(
    () => (session ? fromConversationSession(session) : emptySessionForm),
    [session],
  );

  const {
    register,
    handleSubmit,
    reset,
    setError,
    setValue,
    watch,
    formState: { errors, isSubmitting },
  } = useForm<SessionFormValues>({
    resolver: zodResolver(sessionFormSchema),
    defaultValues: initial,
  });

  React.useEffect(() => {
    if (open) {
      reset(initial);
      setFormError(null);
    }
  }, [open, initial, reset]);

  const channel = watch('channel');
  const status = watch('status');

  async function onSubmit(values: SessionFormValues) {
    setFormError(null);

    const result = isEdit
      ? await updateSessionAction(personId, session, values)
      : await createSessionAction(personId, values);

    if (!result.ok) {
      for (const [field, message] of Object.entries(result.fieldErrors ?? {})) {
        if (
          field === 'title' ||
          field === 'notes' ||
          field === 'channel' ||
          field === 'status' ||
          field === 'startedAt' ||
          field === 'endedAt'
        ) {
          setError(field, { type: 'server', message });
        }
      }
      // The interval rule is enforced in the service, not by field validation,
      // so it arrives as a conflict code rather than a field error.
      if (result.code === 'SESSION_INVALID_INTERVAL') {
        setError('endedAt', { type: 'server', message: result.message });
      } else {
        setFormError(result.message);
      }
      return;
    }

    notify.success(isEdit ? 'Conversation updated' : 'Conversation created', result.data.title);
    onOpenChange(false);
    onSaved?.(result.data);
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!isSubmitting) onOpenChange(next);
      }}
    >
      <DialogContent className="max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{isEdit ? 'Edit conversation' : 'New conversation'}</DialogTitle>
          <DialogDescription>
            A conversation holds the messages of one session with this person. Its start and end are
            the conversation&rsquo;s own clock — every figure is computed against them.
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={(event) => void handleSubmit(onSubmit)(event)} noValidate>
          <div className="space-y-5 px-6">
            {formError ? (
              <Alert variant="destructive">
                <AlertTriangle aria-hidden />
                <AlertDescription>{formError}</AlertDescription>
              </Alert>
            ) : null}

            <Field name="title" label="Title" error={errors.title?.message}>
              {(props) => (
                <Input
                  {...props}
                  {...register('title')}
                  maxLength={MAX_SESSION_TITLE_LENGTH}
                  placeholder="Intake call, 12 March"
                  autoComplete="off"
                />
              )}
            </Field>

            <div className="grid gap-5 sm:grid-cols-2">
              <Field
                name="channel"
                label="Channel"
                error={errors.channel?.message}
                hint={SESSION_CHANNEL_HINTS[channel]}
              >
                {(props) => (
                  <Select
                    value={channel}
                    onValueChange={(value) =>
                      setValue('channel', value as SessionFormValues['channel'], {
                        shouldDirty: true,
                      })
                    }
                  >
                    <SelectTrigger id={props.id} aria-describedby={props['aria-describedby']}>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {SESSION_CHANNELS.map((option) => (
                        <SelectItem key={option} value={option}>
                          {SESSION_CHANNEL_LABELS[option]}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                )}
              </Field>

              <Field
                name="status"
                label="Status"
                error={errors.status?.message}
                hint={SESSION_STATUS_HINTS[status]}
              >
                {(props) => (
                  <Select
                    value={status}
                    onValueChange={(value) =>
                      setValue('status', value as SessionFormValues['status'], {
                        shouldDirty: true,
                      })
                    }
                  >
                    <SelectTrigger id={props.id} aria-describedby={props['aria-describedby']}>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {SESSION_STATUSES.map((option) => (
                        <SelectItem key={option} value={option}>
                          {SESSION_STATUS_LABELS[option]}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                )}
              </Field>

              <Field
                name="startedAt"
                label="Started"
                error={errors.startedAt?.message}
                hint={isEdit ? undefined : 'Leave blank for now.'}
              >
                {(props) => <Input {...props} {...register('startedAt')} type="datetime-local" />}
              </Field>

              <Field
                name="endedAt"
                label="Ended"
                error={errors.endedAt?.message}
                hint="Optional. Closing a conversation stamps this if it is empty."
              >
                {(props) => <Input {...props} {...register('endedAt')} type="datetime-local" />}
              </Field>
            </div>

            <Field
              name="notes"
              label="Notes"
              error={errors.notes?.message}
              hint="Your own notes on the conversation. Reviewer annotations on individual turns arrive in Module 5."
            >
              {(props) => (
                <Textarea
                  {...props}
                  {...register('notes')}
                  rows={3}
                  placeholder="Recorded over the phone; audio transcribed automatically."
                />
              )}
            </Field>
          </div>

          <DialogFooter className="pt-6">
            <Button
              type="button"
              variant="outline"
              onClick={() => onOpenChange(false)}
              disabled={isSubmitting}
            >
              Cancel
            </Button>
            <Button type="submit" disabled={isSubmitting} aria-busy={isSubmitting}>
              {isSubmitting ? <Loader2 className="animate-spin" aria-hidden /> : null}
              {isEdit ? 'Save changes' : 'Create conversation'}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
