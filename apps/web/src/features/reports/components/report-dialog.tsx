'use client';

import { AlertTriangle, ArrowRight, FileText, Loader2, RotateCcw } from 'lucide-react';
import Link from 'next/link';
import * as React from 'react';

import { useReaderTimeZone } from '@/components/layout/reader-time-zone';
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
import { newIdempotencyKey } from '@/lib/api/idempotency';
import { ApiError } from '@/lib/api/problem';
import type { Report, ReportScope } from '@/types/api';

import { type ReportDraft, describeFile, isInFlight, unavailableReason } from '../describe';
import { useReport, useRequestReport } from '../hooks';

import { DownloadReportButton } from './download-report-button';
import { ReportStatusBadge } from './report-status-badge';

/** What each kind of report holds, in the reader's words, before they ask. */
const CONTENTS: Record<ReportScope, readonly string[]> = {
  SESSION: [
    'A summary, and the risk of each of the person’s messages in order',
    'The whole conversation, with each rating in words and the words it rested on',
    'Every reviewer note, and which high-risk messages are still awaiting review',
  ],
  PERSON: [
    'Which way their risk is going, and their levels over time',
    'Every conversation in the range, with its summary',
    'Each high-risk message with the message before and after it, and its notes',
  ],
};

/** A refusal to ask, in a sentence the reader can act on. */
function askProblem(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'REPORT_QUEUE_FULL') {
      return 'You already have three reports being made. When one is ready, ask again.';
    }
    if (error.isNotFound) {
      return 'This person or conversation can no longer be read. It may have been deleted.';
    }
    return error.detailOrMessage;
  }
  return 'The report could not be asked for. Check your connection and try again.';
}

export interface ReportDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description: React.ReactNode;
  /**
   * What will be asked for, without its zone — the reader's is added here
   * (ADR-065). `null` while the reader is still choosing, which keeps the
   * button disabled.
   */
  request: ReportDraft | null;
  /** Choices drawn above the contents, when the source is not fixed. */
  children?: React.ReactNode;
}

/**
 * Ask for a report and follow it until it can be downloaded (M7).
 *
 * One idempotency key per opening of the dialog — per intent, never per
 * attempt (frontend invariant 9) — so a double click or a retried request
 * follows the first report rather than queueing a second. "Try again" after a
 * failure is a new intent, and gets a new key.
 *
 * Closing the dialog does not stop anything: the report is made on the server
 * either way, and waits under Reports.
 */
export function ReportDialog({
  open,
  onOpenChange,
  title,
  description,
  request,
  children,
}: ReportDialogProps) {
  const timeZone = useReaderTimeZone();
  const [key, setKey] = React.useState(newIdempotencyKey);
  const [reportId, setReportId] = React.useState<string | null>(null);
  const ask = useRequestReport();
  const followed = useReport(reportId);
  const report: Report | undefined = followed.data;

  // A closed dialog starts over next time: a new intent, a new key.
  React.useEffect(() => {
    if (open) return;
    setReportId(null);
    setKey(newIdempotencyKey());
    ask.reset();
    // `ask` is stable per mount; resetting on close is all that is wanted.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  function submit() {
    if (!request) return;
    ask.mutate(
      { body: { ...request, timezone: timeZone }, idempotencyKey: key },
      { onSuccess: ({ data }) => setReportId(data.id) },
    );
  }

  function tryAgain() {
    setReportId(null);
    setKey(newIdempotencyKey());
    ask.reset();
  }

  const scope: ReportScope | null = request?.scope ?? null;

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{description}</DialogDescription>
        </DialogHeader>

        {/* The body carries its own inset, as every dialog's does: the
            primitive pads only its header and footer (session-form-dialog). */}
        {report ? (
          <div className="px-6">
            <FollowedReport report={report} />
          </div>
        ) : (
          <div className="space-y-4 px-6">
            {children}
            {scope ? (
              <div className="border-border bg-surface/40 rounded-lg border p-3">
                <p className="text-muted-foreground mb-2 text-xs font-medium uppercase tracking-wide">
                  The PDF will contain
                </p>
                <ul className="space-y-1.5 text-sm">
                  {CONTENTS[scope].map((line) => (
                    <li key={line} className="flex gap-2">
                      <FileText
                        className="text-muted-foreground mt-0.5 size-3.5 shrink-0"
                        aria-hidden
                      />
                      {line}
                    </li>
                  ))}
                </ul>
                <p className="text-muted-foreground mt-3 text-xs leading-relaxed">
                  As on screen, risk and emotion are words, a rating the model was unsure of is
                  marked uncertain, and there are no percentages. Times are in your time zone.
                </p>
              </div>
            ) : null}
            {ask.isError ? (
              <Alert variant="destructive">
                <AlertTriangle aria-hidden />
                <AlertDescription>{askProblem(ask.error)}</AlertDescription>
              </Alert>
            ) : null}
          </div>
        )}

        <DialogFooter className="gap-2 pt-6 sm:gap-2">
          {report ? (
            <>
              <Button asChild variant="ghost">
                <Link href="/reports">
                  All reports
                  <ArrowRight aria-hidden />
                </Link>
              </Button>
              {report.status === 'FAILED' ? (
                <Button onClick={tryAgain}>
                  <RotateCcw aria-hidden />
                  Try again
                </Button>
              ) : report.status === 'READY' ? (
                <DownloadReportButton
                  report={report}
                  size="default"
                  variant="default"
                  label="Download PDF"
                />
              ) : isInFlight(report.status) ? (
                <Button variant="outline" onClick={() => onOpenChange(false)}>
                  Close — it carries on
                </Button>
              ) : null}
            </>
          ) : (
            <>
              <Button variant="ghost" onClick={() => onOpenChange(false)}>
                Cancel
              </Button>
              <Button
                onClick={submit}
                disabled={!request || ask.isPending}
                aria-busy={ask.isPending}
              >
                {ask.isPending ? (
                  <Loader2 className="motion-safe:animate-spin" aria-hidden />
                ) : null}
                Make report
              </Button>
            </>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** The report just asked for, as it moves to Ready, Failed or Withdrawn. */
function FollowedReport({ report }: { report: Report }) {
  const reason = unavailableReason(report);
  const file = describeFile(report);
  return (
    <div
      className="border-border bg-surface/40 space-y-2 rounded-lg border p-4"
      // Announced as it changes, so a screen reader hears "Ready" without
      // having to go looking for it.
      aria-live="polite"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <ReportStatusBadge status={report.status} />
        {file ? <span className="text-muted-foreground text-xs">{file}</span> : null}
      </div>
      <p className="text-sm">
        {report.status === 'READY' ? 'Your report is ready to download.' : reason}
      </p>
      {/* The zone the API resolved, by its canonical name — the one printed on
          the cover — rather than the browser's own spelling of it, which on
          Windows is the legacy alias Asia/Calcutta (ADR-055). */}
      <p className="text-muted-foreground text-xs">Times in the report: {report.timezone}</p>
    </div>
  );
}
