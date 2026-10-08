'use client';

import { CheckCircle2, CircleHelp, Loader2, Sparkles, Square, TriangleAlert } from 'lucide-react';
import * as React from 'react';

import { DisclaimerBanner } from '@/components/shared/disclaimer-banner';
import { ProgressBar } from '@/components/shared/progress-bar';
import { RiskBadge } from '@/components/shared/risk-badge';
import { Button } from '@/components/ui/button';
import { RISK_ORDER } from '@/lib/design/tokens';
import { formatNumber } from '@/lib/format';
import type { SessionAnalysisProgress, SessionStatus } from '@/types/api';

import { batchFraction, type BatchRunSummary } from '../batch';
import { useAnalysis } from '../context';
import { elapsedSeconds } from '../hooks/use-now';
import type { ConversationRunControls } from '../hooks/use-analyse-conversation';
import type { TurnSummary } from '../status';

/**
 * Conversation-level analysis: how much is done, and the button to do the rest.
 *
 * The full decision-support notice is here, at the top of every analysis surface
 * (§11). From `lg` the page does not scroll (M6 review), so it stays in view
 * beside the inspector; on a phone the inspector is a sheet over it, and the
 * sheet carries a copy.
 *
 * ## The run display
 *
 * A real progress bar, from the server's own counts (`up_to_date` over
 * `subject_messages`), not a spinner. Until the first batch answers there are no
 * counts, and the bar is indeterminate — it does not claim a percentage it has
 * not got. A Stop button is always present while running: a conversation can take
 * minutes, and the person must be able to leave without waiting.
 */
export function AnalysisToolbar({
  summary,
  allLoaded,
  controls,
  sessionStatus,
}: {
  summary: TurnSummary;
  /** Whether every turn is loaded — counts are for the whole conversation only then. */
  allLoaded: boolean;
  controls: ConversationRunControls;
  sessionStatus: SessionStatus;
}) {
  const { canAnalyse, disclaimer, now } = useAnalysis();
  const { run, start, stop, dismiss } = controls;

  return (
    <section aria-label="Conversation analysis" className="space-y-3">
      <div className="border-border bg-surface/40 space-y-3 rounded-xl border px-4 py-3">
        <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
          <Counts summary={summary} allLoaded={allLoaded} />

          {canAnalyse && run.phase !== 'running' ? (
            <Button onClick={start} size="sm">
              <Sparkles aria-hidden />
              {summary.awaiting > 0 && allLoaded
                ? `Analyse ${formatNumber(summary.awaiting)} ${summary.awaiting === 1 ? 'message' : 'messages'}`
                : 'Analyse conversation'}
            </Button>
          ) : null}

          {canAnalyse && run.phase === 'running' ? (
            <Button onClick={stop} size="sm" variant="outline">
              <Square aria-hidden />
              Stop
            </Button>
          ) : null}
        </div>

        {run.phase === 'running' ? (
          <RunProgress
            progress={run.progress}
            batches={run.batches}
            completed={run.completed}
            elapsed={elapsedSeconds(run.startedAt, now)}
          />
        ) : null}

        {run.phase === 'finished' ? <RunResult summary={run.summary} onDismiss={dismiss} /> : null}

        {!canAnalyse ? (
          <p className="text-muted-foreground text-sm">
            Analyses are run by researchers. You can read every result, and add notes and tags to
            any message{sessionStatus === 'CLOSED' ? ', including in this closed conversation' : ''}
            .
          </p>
        ) : null}
      </div>

      <DisclaimerBanner text={disclaimer} className="lg:py-2" />
    </section>
  );
}

function Counts({ summary, allLoaded }: { summary: TurnSummary; allLoaded: boolean }) {
  if (summary.analysable === 0) {
    return (
      <p className="text-muted-foreground text-sm">
        No messages from the person to analyse{allLoaded ? ' yet' : ' in those loaded so far'}.
      </p>
    );
  }

  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
      <p className="text-sm">
        <span className="font-medium tabular-nums">
          {formatNumber(summary.analysed)} of {formatNumber(summary.analysable)}
        </span>{' '}
        <span className="text-muted-foreground">
          {summary.analysable === 1 ? 'message' : 'messages'} from the person analysed
          {allLoaded ? '' : ' (loaded so far)'}
        </span>
      </p>

      {summary.analysed > 0 ? (
        <ul
          aria-label="Risk of the analysed messages"
          className="flex flex-wrap items-center gap-1.5"
        >
          {RISK_ORDER.map((level) =>
            summary.risk[level] > 0 ? (
              <li key={level} className="inline-flex items-center gap-1">
                <RiskBadge level={level} size="sm" bare />
                <span className="text-muted-foreground text-xs tabular-nums">
                  {formatNumber(summary.risk[level])}
                </span>
              </li>
            ) : null,
          )}
          {summary.uncertainHigh > 0 ? (
            <li
              className="text-risk-medium inline-flex items-center gap-1 text-xs"
              title="Rated high, but the model was not sure, so not counted as high risk"
            >
              <CircleHelp className="size-3.5" aria-hidden />
              {formatNumber(summary.uncertainHigh)} uncertain
            </li>
          ) : null}
        </ul>
      ) : null}

      {summary.needAttention > 0 ? (
        <span className="text-risk-medium inline-flex items-center gap-1 text-xs">
          <TriangleAlert className="size-3.5" aria-hidden />
          {formatNumber(summary.needAttention)} need another look
        </span>
      ) : null}
    </div>
  );
}

function RunProgress({
  progress,
  batches,
  completed,
  elapsed,
}: {
  progress: SessionAnalysisProgress | null;
  batches: number;
  completed: number;
  elapsed: number;
}) {
  const fraction = progress ? batchFraction(progress) : null;

  return (
    <div role="status" className="space-y-2">
      <ProgressBar
        value={progress ? progress.up_to_date : undefined}
        max={progress?.subject_messages ?? 1}
        label="Conversation analysis progress"
      />
      <p className="text-muted-foreground flex flex-wrap items-center gap-x-3 text-xs tabular-nums">
        <span className="text-foreground inline-flex items-center gap-1.5 font-medium">
          <Loader2 className="size-3 animate-spin" aria-hidden />
          {progress && fraction !== null
            ? `${formatNumber(progress.up_to_date)} of ${formatNumber(progress.subject_messages)} messages up to date`
            : 'Starting…'}
        </span>
        {progress ? <span>{formatNumber(progress.awaiting)} to go</span> : null}
        <span>
          {formatNumber(completed)} analysed this run · {batches}{' '}
          {batches === 1 ? 'batch' : 'batches'}
        </span>
        <span>{elapsed}s</span>
      </p>
    </div>
  );
}

const RESULT_COPY: Record<BatchRunSummary['reason'], string> = {
  done: 'Finished.',
  stalled: 'Stopped: no further message could be completed.',
  contended: 'Nothing to run: the remaining messages are already being analysed.',
  aborted: 'Stopped.',
  error: 'Could not continue.',
  limit: 'Stopped at its safety limit.',
};

function RunResult({ summary, onDismiss }: { summary: BatchRunSummary; onDismiss: () => void }) {
  const ok = summary.reason === 'done' && summary.failed.length === 0;
  const Icon = ok ? CheckCircle2 : TriangleAlert;

  return (
    <div role="status" className="flex flex-wrap items-start gap-x-3 gap-y-2 text-sm">
      <Icon
        className={
          ok ? 'text-risk-low mt-0.5 size-4 shrink-0' : 'text-risk-medium mt-0.5 size-4 shrink-0'
        }
        aria-hidden
      />
      <div className="min-w-0 flex-1 space-y-1">
        <p>
          <span className="font-medium">{RESULT_COPY[summary.reason]}</span>{' '}
          <span className="text-muted-foreground">
            {formatNumber(summary.completed)} {summary.completed === 1 ? 'message' : 'messages'}{' '}
            analysed
            {summary.failed.length > 0
              ? `, ${formatNumber(summary.failed.length)} failed (message${summary.failed.length === 1 ? '' : 's'} ${summary.failed
                  .slice(0, 8)
                  .map((outcome) => outcome.sequence_no)
                  .join(', ')}${summary.failed.length > 8 ? '…' : ''})`
              : ''}
            .
          </span>
        </p>
        {summary.reason !== 'done' || summary.failed.length > 0 ? (
          <p className="text-muted-foreground text-xs">
            {summary.reason === 'aborted'
              ? 'A batch already under way may have finished; the counts above are read back from the server. '
              : ''}
            Running it again continues where this stopped; finished messages are skipped.
          </p>
        ) : null}
      </div>
      <Button variant="ghost" size="sm" onClick={onDismiss}>
        Dismiss
      </Button>
    </div>
  );
}
