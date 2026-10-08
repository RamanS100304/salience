'use client';

import { ChevronDown, History, Loader2 } from 'lucide-react';
import * as React from 'react';

import { EmotionChip } from '@/components/shared/emotion-chip';
import { ErrorState } from '@/components/shared/error-state';
import { RiskBadge } from '@/components/shared/risk-badge';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import { useReaderTimeZone } from '@/components/layout/reader-time-zone';
import { formatDateTime, formatDuration } from '@/lib/format';
import { cn } from '@/lib/utils';
import type { Prediction } from '@/types/api';

import { usePredictionHistory } from '../hooks/use-prediction-history';
import { MODEL_SLOTS, describeModel } from '../staleness';

/**
 * Every analysis a turn has had, newest first.
 *
 * A turn is analysed again whenever the models change, and each attempt is kept
 * (ADR-035): a prediction is a record of what one specific model said, and the
 * history is how a reviewer sees that the answer moved when the model did. It is
 * collapsed by default and fetched only when opened, so selecting a turn costs
 * nothing extra.
 */
export function PredictionHistory({
  messageId,
  currentId,
}: {
  messageId: string;
  /** The prediction the timeline is showing, marked "Current". */
  currentId: string | null;
}) {
  const [open, setOpen] = React.useState(false);
  const history = usePredictionHistory(messageId, open);
  const panelId = React.useId();

  return (
    <div className="border-border rounded-lg border">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((value) => !value)}
        className="hover:bg-accent/30 focus-visible:ring-ring/50 flex w-full items-center gap-2 rounded-lg px-3 py-2.5 text-left text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2"
      >
        <History className="text-muted-foreground size-4" aria-hidden />
        Analysis history
        {history.total !== null ? (
          <span className="text-muted-foreground text-xs font-normal tabular-nums">
            {history.total}
          </span>
        ) : null}
        <ChevronDown
          className={cn(
            'text-muted-foreground ml-auto size-4 transition-transform',
            open && 'rotate-180',
          )}
          aria-hidden
        />
      </button>

      {open ? (
        <div id={panelId} className="border-border border-t px-3 py-3">
          {history.isPending ? (
            <div className="space-y-2" aria-busy="true" aria-label="Loading history">
              <Skeleton className="h-14 rounded-md" />
              <Skeleton className="h-14 rounded-md" />
            </div>
          ) : history.isError ? (
            <ErrorState
              variant="bare"
              title="The history could not be loaded"
              error={history.error}
              className="py-6"
              action={
                <Button variant="outline" size="sm" onClick={() => void history.refetch()}>
                  Try again
                </Button>
              }
            />
          ) : history.predictions.length === 0 ? (
            <p className="text-muted-foreground text-sm">This message has not been analysed yet.</p>
          ) : (
            <>
              <ol className="space-y-2">
                {history.predictions.map((prediction) => (
                  <HistoryRow
                    key={prediction.id}
                    prediction={prediction}
                    current={prediction.id === currentId}
                  />
                ))}
              </ol>
              {history.hasNextPage ? (
                <div className="flex justify-center pt-3">
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => void history.fetchNextPage()}
                    disabled={history.isFetchingNextPage}
                  >
                    {history.isFetchingNextPage ? (
                      <Loader2 className="animate-spin" aria-hidden />
                    ) : null}
                    Show older
                  </Button>
                </div>
              ) : null}
            </>
          )}
        </div>
      ) : null}
    </div>
  );
}

function HistoryRow({ prediction, current }: { prediction: Prediction; current: boolean }) {
  const timeZone = useReaderTimeZone();
  const { result } = prediction;

  return (
    <li
      className={cn(
        'space-y-2 rounded-md border px-3 py-2.5',
        current ? 'border-primary/40 bg-primary/5' : 'border-border bg-surface/30',
      )}
    >
      <div className="flex flex-wrap items-center gap-2">
        {prediction.status === 'COMPLETED' && result ? (
          <>
            <RiskBadge level={result.risk_level} size="sm" />
            <EmotionChip emotion={result.primary_emotion} size="sm" />
          </>
        ) : (
          <Badge variant={prediction.status === 'FAILED' ? 'danger' : 'outline'}>
            {prediction.status === 'FAILED' ? 'Failed' : 'Running'}
          </Badge>
        )}
        {current ? <Badge variant="default">Current</Badge> : null}
        <time
          dateTime={prediction.created_at}
          className="text-muted-foreground ml-auto text-xs"
          title={formatDateTime(prediction.created_at, timeZone)}
        >
          {formatDateTime(prediction.created_at, timeZone)}
        </time>
      </div>

      <dl className="text-muted-foreground grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 font-mono text-[11px]">
        {MODEL_SLOTS.map((slot) => (
          <React.Fragment key={slot}>
            <dt className="capitalize">{slot}</dt>
            <dd className="truncate">{describeModel(prediction.models[slot])}</dd>
          </React.Fragment>
        ))}
        {prediction.latency_ms !== null ? (
          <>
            <dt>Took</dt>
            <dd>{formatDuration(prediction.latency_ms)}</dd>
          </>
        ) : null}
      </dl>

      {prediction.status === 'FAILED' && prediction.error ? (
        <p className="text-destructive text-xs">
          <span className="font-mono">{prediction.error.code}</span> — {prediction.error.message}
        </p>
      ) : null}
    </li>
  );
}
