'use client';

import { AlertTriangle, CheckCircle2, FileUp, Loader2, Upload } from 'lucide-react';
import * as React from 'react';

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
import { Label } from '@/components/ui/label';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { Textarea } from '@/components/ui/textarea';
import { formatNumber } from '@/lib/format';
import { notify } from '@/lib/toast';

import { useImportTranscript } from '../hooks/use-import-transcript';
import { MAX_BULK_MESSAGES } from '../chunk';
import { MAX_IMPORT_MESSAGES, type TranscriptFormat, parseTranscript } from '../parse';
import { SPEAKER_LABELS } from '../schemas';

/**
 * Import a transcript from a file or a paste.
 *
 * The dialog is built around one principle: **nothing is sent until the person
 * has seen what will be sent.** The parse runs on every change, and the preview
 * shows the turn count, the first few turns as they were understood, and every
 * rejected line with its line number. Import is a destructive-ish act on a
 * research dataset — a transcript that silently loses three rows to a stray
 * comma is worse than one that refuses to import at all.
 */

/** A hand-pasted transcript is small; a mis-selected file is not. */
const MAX_FILE_BYTES = 5 * 1024 * 1024;

const FORMAT_LABELS: Record<TranscriptFormat | 'auto', string> = {
  auto: 'Detect automatically',
  json: 'JSON',
  csv: 'CSV',
  text: 'Plain text',
};

interface ImportDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  sessionId: string;
}

export function ImportDialog({ open, onOpenChange, sessionId }: ImportDialogProps) {
  const { state, run, reset } = useImportTranscript(sessionId);
  const [source, setSource] = React.useState('');
  const [format, setFormat] = React.useState<TranscriptFormat | 'auto'>('auto');
  const [fileName, setFileName] = React.useState<string | null>(null);
  const fileInputRef = React.useRef<HTMLInputElement>(null);

  React.useEffect(() => {
    if (!open) return;
    setSource('');
    setFormat('auto');
    setFileName(null);
    reset();
  }, [open, reset]);

  const parsed = React.useMemo(
    () => (source.trim() === '' ? null : parseTranscript(source, format)),
    [source, format],
  );

  const running = state.phase === 'running';
  const chunks = parsed ? Math.ceil(parsed.messages.length / MAX_BULK_MESSAGES) : 0;

  async function handleFile(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;

    if (file.size > MAX_FILE_BYTES) {
      notify.error(
        'That file is too large',
        `Transcripts are read in the browser, so this dialog stops at ${MAX_FILE_BYTES / 1024 / 1024} MB.`,
      );
      event.target.value = '';
      return;
    }

    setFileName(file.name);
    setSource(await file.text());
  }

  async function handleImport() {
    if (!parsed || parsed.messages.length === 0) return;
    const succeeded = await run(parsed.messages);
    if (succeeded) {
      notify.success(
        'Transcript imported',
        `${formatNumber(parsed.messages.length)} messages added to the conversation.`,
      );
      onOpenChange(false);
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!running) onOpenChange(next);
      }}
    >
      <DialogContent className="max-h-[90vh] max-w-2xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Import a transcript</DialogTitle>
          <DialogDescription>
            Choose a file or paste the conversation. Turns are added in the order given, and nothing
            is sent until you have seen what was understood.
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-5 px-6">
          <div className="flex flex-wrap items-end gap-3">
            <div className="space-y-2">
              <Label htmlFor="import-format">Format</Label>
              <Select
                value={format}
                onValueChange={(value) => setFormat(value as TranscriptFormat | 'auto')}
                disabled={running}
              >
                <SelectTrigger id="import-format" className="w-52">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {(['auto', 'json', 'csv', 'text'] as const).map((option) => (
                    <SelectItem key={option} value={option}>
                      {FORMAT_LABELS[option]}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-2">
              <span className="text-sm font-medium leading-none">File</span>
              <div className="flex items-center gap-2">
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".csv,.json,.txt,text/csv,application/json,text/plain"
                  onChange={(event) => void handleFile(event)}
                  className="sr-only"
                  id="import-file"
                />
                <Button
                  type="button"
                  variant="outline"
                  disabled={running}
                  onClick={() => fileInputRef.current?.click()}
                >
                  <FileUp aria-hidden />
                  Choose file
                </Button>
                {fileName ? (
                  <span className="text-muted-foreground max-w-48 truncate text-xs">
                    {fileName}
                  </span>
                ) : null}
              </div>
            </div>
          </div>

          <div className="space-y-2">
            <Label htmlFor="import-source">Transcript</Label>
            <Textarea
              id="import-source"
              value={source}
              onChange={(event) => {
                setSource(event.target.value);
                setFileName(null);
              }}
              disabled={running}
              rows={8}
              spellCheck={false}
              placeholder={'Client: I have not slept in three weeks.\nCounsellor: Since when?'}
              className="font-mono text-xs"
            />
            <p className="text-muted-foreground text-xs">
              CSV needs a <code>content</code> column; <code>speaker</code> and <code>sent_at</code>{' '}
              are optional. JSON takes an array of messages. Plain text takes one message per line,
              optionally prefixed with a speaker.
            </p>
          </div>

          {parsed ? <ParsePreview parsed={parsed} chunks={chunks} /> : null}

          {state.phase === 'running' ? (
            <ImportProgressBar
              created={state.progress.created}
              total={state.progress.total}
              chunk={state.progress.chunk}
              chunks={state.progress.chunks}
            />
          ) : null}

          {state.phase === 'failed' ? (
            <Alert variant="destructive">
              <AlertTriangle aria-hidden />
              <AlertDescription>
                <p>{state.message}</p>
                {state.partial ? (
                  <p className="mt-2">
                    {formatNumber(state.created)} of {formatNumber(state.total)} turns were written
                    before it stopped, and they are now in the transcript. Nothing is retried
                    automatically — a repeated import cannot tell a lost response from a failed
                    write, and would duplicate the section. Check the transcript, then import the
                    remainder.
                  </p>
                ) : null}
              </AlertDescription>
            </Alert>
          ) : null}
        </div>

        <DialogFooter className="pt-6">
          <Button
            type="button"
            variant="outline"
            onClick={() => onOpenChange(false)}
            disabled={running}
          >
            {state.phase === 'failed' ? 'Close' : 'Cancel'}
          </Button>
          <Button
            type="button"
            onClick={() => void handleImport()}
            disabled={running || !parsed || parsed.messages.length === 0}
            aria-busy={running}
          >
            {running ? <Loader2 className="animate-spin" aria-hidden /> : <Upload aria-hidden />}
            {parsed && parsed.messages.length > 0
              ? `Import ${formatNumber(parsed.messages.length)} messages`
              : 'Import'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function ParsePreview({
  parsed,
  chunks,
}: {
  parsed: ReturnType<typeof parseTranscript>;
  chunks: number;
}) {
  const preview = parsed.messages.slice(0, 4);

  return (
    <div className="border-border space-y-4 rounded-lg border p-4">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm">
        <span className="font-medium">
          {formatNumber(parsed.messages.length)} of {formatNumber(parsed.rowsSeen)} rows ready
        </span>
        <span className="text-muted-foreground text-xs">
          read as {FORMAT_LABELS[parsed.format]}
        </span>
        {chunks > 1 ? (
          <span className="text-muted-foreground text-xs">
            sent as {chunks} requests of up to {MAX_BULK_MESSAGES}
          </span>
        ) : null}
      </div>

      {parsed.normalisedSpeakers.length > 0 ? (
        /* The importer accepts a synonym rather than refusing the file, so it
           has to say which synonym it accepted. A mapping the user cannot see
           is indistinguishable from the importer ignoring them — which is
           exactly how "Therapist was silently accepted" reads. */
        <div className="border-border/70 rounded-md border border-dashed px-3 py-2">
          <p className="text-muted-foreground text-xs font-medium">Speakers recognised</p>
          <ul className="mt-1.5 space-y-1">
            {parsed.normalisedSpeakers.map((mapping) => (
              <li key={`${mapping.from}-${mapping.to}`} className="text-xs">
                <span className="font-medium">{mapping.from}</span>
                <span className="text-muted-foreground"> read as </span>
                <span className="font-medium">{SPEAKER_LABELS[mapping.to]}</span>
                <span className="text-muted-foreground">
                  {' '}
                  · {mapping.rows} {mapping.rows === 1 ? 'row' : 'rows'}
                </span>
              </li>
            ))}
          </ul>
          <p className="text-muted-foreground/70 mt-1.5 text-[11px]">
            Only the person’s messages are analysed. If a mapping is wrong, correct the file before
            importing.
          </p>
        </div>
      ) : null}

      {preview.length > 0 ? (
        <ol className="space-y-2">
          {preview.map((message, index) => (
            <li key={index} className="flex gap-3 text-xs">
              <span className="text-muted-foreground w-20 shrink-0 font-medium">
                {SPEAKER_LABELS[message.speaker ?? 'SUBJECT']}
              </span>
              <span className="text-muted-foreground line-clamp-2 flex-1">{message.content}</span>
            </li>
          ))}
          {parsed.messages.length > preview.length ? (
            <li className="text-muted-foreground/70 text-xs">
              …and {formatNumber(parsed.messages.length - preview.length)} more.
            </li>
          ) : null}
        </ol>
      ) : null}

      {parsed.issues.length > 0 ? (
        <Alert variant="destructive">
          <AlertTriangle aria-hidden />
          <AlertDescription>
            <p className="font-medium">
              {parsed.issues.length === 1
                ? '1 row will not be imported'
                : `${formatNumber(parsed.issues.length)} rows will not be imported`}
            </p>
            <ul className="mt-2 space-y-1">
              {parsed.issues.slice(0, 5).map((issue, index) => (
                <li key={index}>
                  Line {issue.line}: {issue.message}
                </li>
              ))}
              {parsed.issues.length > 5 ? (
                <li>…and {formatNumber(parsed.issues.length - 5)} more.</li>
              ) : null}
            </ul>
          </AlertDescription>
        </Alert>
      ) : parsed.messages.length > 0 ? (
        <p className="text-risk-low flex items-center gap-2 text-xs">
          <CheckCircle2 className="size-3.5" aria-hidden />
          Every row was understood.
          {parsed.messages.length === MAX_IMPORT_MESSAGES
            ? ` This is the per-import ceiling of ${formatNumber(MAX_IMPORT_MESSAGES)}.`
            : ''}
        </p>
      ) : null}
    </div>
  );
}

function ImportProgressBar({
  created,
  total,
  chunk,
  chunks,
}: {
  created: number;
  total: number;
  chunk: number;
  chunks: number;
}) {
  const percent = total === 0 ? 0 : Math.round((created / total) * 100);

  return (
    <div className="space-y-2">
      <div
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={total}
        aria-valuenow={created}
        aria-label="Import progress"
        className="bg-surface-elevated h-1.5 w-full overflow-hidden rounded-full"
      >
        <div
          className="bg-primary ease-pulse h-full rounded-full transition-all duration-300"
          style={{ width: `${percent}%` }}
        />
      </div>
      <p className="text-muted-foreground text-xs" aria-live="polite">
        Request {chunk} of {chunks} — {formatNumber(created)} of {formatNumber(total)} messages
        written. Requests are sent one at a time so the messages keep their order.
      </p>
    </div>
  );
}
