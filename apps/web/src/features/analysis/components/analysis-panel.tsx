'use client';

import { AlertTriangle, Ban, Info, Loader2, RefreshCw, RotateCcw, Sparkles, X } from 'lucide-react';
import * as React from 'react';

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { ProgressBar } from '@/components/shared/progress-bar';
import { SPEAKER_LABELS } from '@/components/shared/speaker-badge';
import { formatDateTime, formatDuration } from '@/lib/format';
import type { Prediction, TranscriptMessage } from '@/types/api';

import { type AnalyseFailure } from '../errors';
import { placeTokens } from '../highlight';
import { useTurnState } from '../hooks/use-turn-state';
import { type ModelDrift, MODEL_SLOTS, MODEL_SLOT_LABELS, describeModel } from '../staleness';
import type { TurnAnalysis } from '../status';
import { AnalysisSummary } from './analysis-summary';
import { ExplainabilityHighlighter, HighlightLegend } from './explainability-highlighter';
import { InspectorNotice } from './inspector-notice';
import { PredictionHistory } from './prediction-history';
import { TokenWeightBar } from './token-weight-bar';

/**
 * The analysis half of the inspector: whatever is true of this turn right now.
 *
 * One switch over `TurnAnalysis`, so every state has a branch and a new one is a
 * compile error. A failure from this tab's own request sits above whichever
 * state the turn is in — a failed *re*-analysis leaves the earlier result on
 * screen, which is the useful thing, with the failure explained over it.
 */
export function AnalysisPanel({ message }: { message: TranscriptMessage }) {
  const { analysis, busy, elapsed, failure, canAnalyse, analyse, dismissFailure } =
    useTurnState(message);

  const shownFailure = failure ?? failureFromAttempt(analysis);

  return (
    <div className="space-y-4">
      {busy ? <Analysing elapsed={elapsed} reanalysing={analysis.kind === 'ready'} /> : null}

      {shownFailure ? (
        <FailureAlert
          failure={shownFailure}
          onRetry={canAnalyse && shownFailure.retryable && !busy ? analyse : undefined}
          onDismiss={failure ? dismissFailure : undefined}
        />
      ) : null}

      <AnalysisBody
        message={message}
        analysis={analysis}
        busy={busy}
        canAnalyse={canAnalyse}
        analyse={analyse}
      />
    </div>
  );
}

function AnalysisBody({
  message,
  analysis,
  busy,
  canAnalyse,
  analyse,
}: {
  message: TranscriptMessage;
  analysis: TurnAnalysis;
  busy: boolean;
  canAnalyse: boolean;
  analyse: () => void;
}) {
  switch (analysis.kind) {
    case 'not_analysable':
      return (
        <>
          <PlainText text={message.content} />
          <InspectorNotice icon={Ban} title="Recorded for context, not analysed">
            <p>
              Only the subject’s own turns are scored for distress. A{' '}
              {SPEAKER_LABELS[analysis.speaker].toLowerCase()} turn is kept so the conversation
              reads in full, and running a model over it would attribute its words to the subject.
            </p>
          </InspectorNotice>
        </>
      );

    case 'unanalysed':
      return (
        <>
          <PlainText text={message.content} />
          {busy ? null : (
            <InspectorNotice
              icon={Sparkles}
              title="Not analysed yet"
              action={
                canAnalyse ? (
                  <Button size="sm" onClick={analyse}>
                    <Sparkles aria-hidden />
                    Analyse this turn
                  </Button>
                ) : undefined
              }
            >
              <p>
                {canAnalyse
                  ? 'Run the models over this turn to see its risk level, emotion and the words that drove them.'
                  : 'Your role can read analyses but not run them. A researcher can analyse this turn, and you can still add notes and tags below.'}
              </p>
            </InspectorNotice>
          )}
        </>
      );

    case 'running':
      // `busy` is always true here, so the banner above already says so.
      return <PlainText text={message.content} />;

    case 'stalled':
      return (
        <>
          <PlainText text={message.content} />
          <InspectorNotice
            icon={AlertTriangle}
            tone="warning"
            title="An analysis of this turn stopped responding"
            action={
              canAnalyse && !busy ? (
                <Button size="sm" onClick={analyse}>
                  <RotateCcw aria-hidden />
                  Analyse again
                </Button>
              ) : undefined
            }
          >
            <p>
              It has been running for more than five minutes, which is longer than the server waits.
              Starting a new one clears it.
            </p>
          </InspectorNotice>
        </>
      );

    case 'failed':
      return (
        <>
          <PlainText text={message.content} />
          <InspectorNotice icon={Info} title="No result for this turn">
            <p>The latest attempt failed, so there is nothing to show yet.</p>
          </InspectorNotice>
          <PredictionHistory messageId={message.id} currentId={analysis.prediction.id} />
        </>
      );

    case 'ready':
      return (
        <ReadyAnalysis
          message={message}
          analysis={analysis}
          busy={busy}
          canAnalyse={canAnalyse}
          analyse={analyse}
        />
      );
  }
}

// ---------------------------------------------------------------------------

function PlainText({ text }: { text: string }) {
  return (
    <p className="border-border bg-surface/40 whitespace-pre-wrap break-words rounded-lg border px-4 py-3 text-sm leading-7">
      {text}
    </p>
  );
}

function Analysing({ elapsed, reanalysing = false }: { elapsed: number; reanalysing?: boolean }) {
  return (
    <div
      role="status"
      className="border-primary/30 bg-primary/5 space-y-2.5 rounded-lg border px-4 py-3"
    >
      <div className="flex items-center justify-between gap-3 text-sm">
        <span className="flex items-center gap-2 font-medium">
          <Loader2 className="text-primary size-4 animate-spin" aria-hidden />
          {reanalysing ? 'Re-analysing with the current models…' : 'Analysing…'}
        </span>
        <span className="text-muted-foreground font-mono text-xs tabular-nums">{elapsed}s</span>
      </div>
      <ProgressBar max={1} label="Analysis in progress" />
      <p className="text-muted-foreground text-xs">
        A turn usually takes a couple of seconds. It can take longer while the model is busy.
      </p>
    </div>
  );
}

/** The failure a prediction row records, shaped like one this tab observed. */
function failureFromAttempt(analysis: TurnAnalysis): AnalyseFailure | null {
  if (analysis.kind !== 'failed') return null;
  return {
    kind: 'provider',
    title: 'The latest analysis failed',
    detail: analysis.error?.message ?? 'The attempt did not complete.',
    retryable: true,
    refreshAttempt: false,
    code: analysis.error?.code ?? null,
  };
}

function FailureAlert({
  failure,
  onRetry,
  onDismiss,
}: {
  failure: AnalyseFailure;
  onRetry?: () => void;
  onDismiss?: () => void;
}) {
  return (
    <Alert variant="destructive" className="items-start">
      <AlertTriangle aria-hidden />
      <div className="min-w-0 flex-1 space-y-2">
        <AlertTitle>{failure.title}</AlertTitle>
        <AlertDescription className="space-y-2">
          <p>{failure.detail}</p>
          {failure.code ? <p className="font-mono text-[11px] opacity-80">{failure.code}</p> : null}
          {onRetry ? (
            <Button size="sm" variant="outline" onClick={onRetry}>
              <RotateCcw aria-hidden />
              Try again
            </Button>
          ) : null}
        </AlertDescription>
      </div>
      {onDismiss ? (
        <button
          type="button"
          onClick={onDismiss}
          className="hover:bg-destructive/10 focus-visible:ring-ring/50 rounded p-1 focus-visible:outline-none focus-visible:ring-2"
        >
          <X className="size-4" aria-hidden />
          <span className="sr-only">Dismiss</span>
        </button>
      ) : null}
    </Alert>
  );
}

// ---------------------------------------------------------------------------

function ReadyAnalysis({
  message,
  analysis,
  busy,
  canAnalyse,
  analyse,
}: {
  message: TranscriptMessage;
  analysis: Extract<TurnAnalysis, { kind: 'ready' }>;
  busy: boolean;
  canAnalyse: boolean;
  analyse: () => void;
}) {
  const { result, prediction, drift, textEdited } = analysis;
  const [activeToken, setActiveToken] = React.useState<number | null>(null);

  // Re-placed only when the text or the explanation changes, not on every hover.
  const placement = React.useMemo(
    () => placeTokens(message.content, result.explainability),
    [message.content, result.explainability],
  );
  const placed = React.useMemo(() => new Set(placement.placed), [placement]);

  return (
    <div className="space-y-4">
      <AnalysisSummary result={result} />

      <section aria-labelledby="why-heading" className="space-y-3">
        <h3 id="why-heading" className="text-sm font-medium">
          What drove it
        </h3>

        {result.explainability.length === 0 ? (
          <>
            <PlainText text={message.content} />
            <p className="text-muted-foreground text-sm">
              The explainer did not single out any words for this turn.
            </p>
          </>
        ) : (
          <>
            <div className="border-border bg-surface/40 rounded-lg border px-4 py-3">
              <ExplainabilityHighlighter
                placement={placement}
                activeIndex={activeToken}
                onActiveChange={setActiveToken}
              />
            </div>
            <HighlightLegend />

            {placement.unplaced.length > 0 ? (
              <InspectorNotice
                icon={AlertTriangle}
                tone="warning"
                title="Some words are not in the text"
              >
                <p>
                  {placement.unplaced.length === 1
                    ? '1 explanation word was'
                    : `${placement.unplaced.length} explanation words were`}{' '}
                  not found in the turn as it reads now, so{' '}
                  {placement.unplaced.length === 1 ? 'it is' : 'they are'} listed below but not
                  highlighted. This usually means the turn was edited after it was analysed.
                </p>
              </InspectorNotice>
            ) : null}

            <TokenWeightBar
              tokens={result.explainability}
              placed={placed}
              activeIndex={activeToken}
              onActiveChange={setActiveToken}
            />
          </>
        )}
      </section>

      {drift.length > 0 ? (
        <StaleNotice drift={drift} canAnalyse={canAnalyse} busy={busy} analyse={analyse} />
      ) : null}

      {textEdited ? (
        <InspectorNotice icon={AlertTriangle} tone="warning" title="Edited since this analysis">
          <p>
            The turn’s text changed after this analysis began, so the result may describe words that
            are no longer there. Analyses are kept one per model version, so this one cannot be
            refreshed until the models change.
          </p>
        </InspectorNotice>
      ) : null}

      <ModelLine prediction={prediction} />

      <PredictionHistory messageId={message.id} currentId={prediction.id} />
    </div>
  );
}

function StaleNotice({
  drift,
  canAnalyse,
  busy,
  analyse,
}: {
  drift: readonly ModelDrift[];
  canAnalyse: boolean;
  busy: boolean;
  analyse: () => void;
}) {
  return (
    <InspectorNotice
      icon={AlertTriangle}
      tone="warning"
      title="Analysed by an earlier model"
      action={
        canAnalyse && !busy ? (
          <Button size="sm" variant="outline" onClick={analyse}>
            <RefreshCw aria-hidden />
            Re-analyse with the current models
          </Button>
        ) : undefined
      }
    >
      <p>
        This result is still a true record of what that model said, but a turn analysed by a
        different model is not directly comparable with the rest.
      </p>
      <ul className="font-mono text-[11px]">
        {drift.map((entry) => (
          <li key={entry.slot}>
            {MODEL_SLOT_LABELS[entry.slot]}: {describeModel(entry.used)} →{' '}
            {describeModel(entry.running)}
          </li>
        ))}
      </ul>
      {!canAnalyse ? <p>A researcher can re-run it.</p> : null}
    </InspectorNotice>
  );
}

function ModelLine({ prediction }: { prediction: Prediction }) {
  return (
    <div className="space-y-1.5">
      <dl className="text-muted-foreground grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 font-mono text-[11px]">
        {MODEL_SLOTS.map((slot) => (
          <React.Fragment key={slot}>
            <dt>{MODEL_SLOT_LABELS[slot]}</dt>
            <dd className="truncate">{describeModel(prediction.models[slot])}</dd>
          </React.Fragment>
        ))}
      </dl>
      <p className="text-muted-foreground text-xs">
        Analysed {prediction.completed_at ? formatDateTime(prediction.completed_at) : ''}
        {prediction.latency_ms !== null ? ` · took ${formatDuration(prediction.latency_ms)}` : ''}
      </p>
    </div>
  );
}
