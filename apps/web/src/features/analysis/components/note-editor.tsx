'use client';

import { AlertTriangle, Loader2 } from 'lucide-react';
import * as React from 'react';

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { Textarea } from '@/components/ui/textarea';
import { cn } from '@/lib/utils';

import { MAX_NOTE_LENGTH, noteFormSchema } from '../schemas';

/**
 * The one text box a note is typed or edited in.
 *
 * Shared by adding and editing because they differ in only three ways — the
 * button's label, whether there is a Cancel, and whether the text may be left
 * unchanged — and two copies of a validated textarea drift on exactly the
 * details (the character count, Ctrl+Enter, the trimmed length) a reviewer
 * notices.
 */
interface NoteEditorProps {
  id: string;
  label: string;
  initialValue?: string;
  submitLabel: string;
  placeholder?: string;
  pending: boolean;
  /** Edit mode refuses to save text identical to what is stored. */
  requireChange?: boolean;
  autoFocus?: boolean;
  onSubmit: (body: string) => void | Promise<void>;
  onCancel?: () => void;
  /** Shown above the box, e.g. a conflict explanation. */
  notice?: React.ReactNode;
}

export function NoteEditor({
  id,
  label,
  initialValue = '',
  submitLabel,
  placeholder,
  pending,
  requireChange = false,
  autoFocus = false,
  onSubmit,
  onCancel,
  notice,
}: NoteEditorProps) {
  const [value, setValue] = React.useState(initialValue);
  const ref = React.useRef<HTMLTextAreaElement>(null);

  React.useEffect(() => {
    if (autoFocus) {
      const element = ref.current;
      element?.focus();
      element?.setSelectionRange(element.value.length, element.value.length);
    }
  }, [autoFocus]);

  const parsed = noteFormSchema.safeParse({ body: value });
  const trimmedLength = value.trim().length;
  const tooLong = trimmedLength > MAX_NOTE_LENGTH;
  const unchanged = requireChange && value.trim() === initialValue.trim();
  const canSubmit = parsed.success && !unchanged && !pending;
  const helpId = `${id}-help`;

  async function submit() {
    if (!canSubmit || !parsed.success) return;
    await onSubmit(parsed.data.body);
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        void submit();
      }}
      className="space-y-2"
    >
      {notice}

      <Label htmlFor={id} className="sr-only">
        {label}
      </Label>
      <Textarea
        id={id}
        ref={ref}
        value={value}
        onChange={(event) => setValue(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === 'Enter' && (event.metaKey || event.ctrlKey)) {
            event.preventDefault();
            void submit();
          }
          if (event.key === 'Escape' && onCancel) {
            event.preventDefault();
            event.stopPropagation();
            onCancel();
          }
        }}
        rows={3}
        placeholder={placeholder}
        aria-invalid={tooLong ? true : undefined}
        aria-describedby={helpId}
        disabled={pending}
        className="min-h-20 resize-y text-sm"
      />

      <div className="flex flex-wrap items-center justify-between gap-2">
        <p
          id={helpId}
          className={cn(
            'text-xs tabular-nums',
            tooLong ? 'text-destructive' : 'text-muted-foreground',
          )}
        >
          {tooLong
            ? `${trimmedLength - MAX_NOTE_LENGTH} characters over the ${MAX_NOTE_LENGTH.toLocaleString()} limit`
            : `${trimmedLength.toLocaleString()} / ${MAX_NOTE_LENGTH.toLocaleString()} · Ctrl+Enter saves`}
        </p>
        <div className="flex items-center gap-2">
          {onCancel ? (
            <Button type="button" variant="ghost" size="sm" onClick={onCancel} disabled={pending}>
              Cancel
            </Button>
          ) : null}
          <Button type="submit" size="sm" disabled={!canSubmit} aria-busy={pending}>
            {pending ? <Loader2 className="animate-spin" aria-hidden /> : null}
            {submitLabel}
          </Button>
        </div>
      </div>
    </form>
  );
}

/** The explanation shown over an editor when the note moved under it. */
export function ConflictNotice({
  editor,
  latestBody,
}: {
  /** Who saved the newer version, if the thread says. */
  editor: string | null;
  latestBody: string;
}) {
  return (
    <Alert className="border-risk-medium/40 bg-risk-medium/10 items-start">
      <AlertTriangle className="text-risk-medium" aria-hidden />
      <div className="min-w-0 flex-1 space-y-2">
        <AlertTitle>This note changed while you were editing</AlertTitle>
        <AlertDescription className="space-y-2">
          <p>
            {editor ? `${editor} saved` : 'Someone saved'} a newer version. Your text is kept below;
            saving now replaces theirs, so check what it said first:
          </p>
          <blockquote className="border-risk-medium/50 whitespace-pre-wrap break-words border-l-2 pl-3 text-sm">
            {latestBody}
          </blockquote>
        </AlertDescription>
      </div>
    </Alert>
  );
}
