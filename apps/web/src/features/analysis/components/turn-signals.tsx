'use client';

import {
  AlertTriangle,
  CircleHelp,
  Loader2,
  MessageSquareText,
  RotateCcw,
  Sparkles,
} from 'lucide-react';
import * as React from 'react';

import { EmotionChip } from '@/components/shared/emotion-chip';
import { RiskBadge } from '@/components/shared/risk-badge';
import { useTurnSelection } from '@/components/shared/turn-selection';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { formatNumber } from '@/lib/format';
import { cn } from '@/lib/utils';
import type { TurnSlotProps } from '@/types/domain';
import type { RiskLevel } from '@/types/api';

import { certainty } from '../certainty';
import { useAnalysis } from '../context';
import { useTurnState } from '../hooks/use-turn-state';
import { needsAttention, turnRisk } from '../status';
import { TagChips } from './tag-chip';

/**
 * What the timeline says about a turn: its finding, its state, its annotations.
 *
 * Two components, because the transcript row has two places to hang them (see
 * `TurnSlots`): `TurnMeta` joins the header line — risk, emotion, state — and
 * `TurnFooter` sits under the text — tags, notes, and the one-click action. A
 * row with nothing to say renders nothing for either.
 *
 * Every state is words as well as colour. The coloured stripe down the row's
 * edge is the glance; the badge beside the message number is the finding. A
 * risk rating the model was unsure of says "Uncertain" beside it, so the row
 * agrees with the figures, which do not count it (see `certainty.ts`).
 */

/** The stripe down a row's edge. Written out in full so Tailwind can see each class. */
const RISK_STRIPE: Record<RiskLevel, string> = {
  High: 'bg-risk-high',
  Medium: 'bg-risk-medium',
  Low: 'bg-risk-low',
};

export function TurnMeta({ message }: TurnSlotProps) {
  const { riskThreshold } = useAnalysis();
  const { analysis, busy, elapsed, failure } = useTurnState(message);
  const risk = turnRisk(analysis);
  const uncertain =
    analysis.kind === 'ready' && certainty(analysis.result, riskThreshold).riskUncertain;

  return (
    <>
      {risk ? (
        <span
          aria-hidden
          className={cn(
            'pointer-events-none absolute inset-y-2 left-0 w-[3px] rounded-full',
            RISK_STRIPE[risk],
          )}
        />
      ) : null}

      {analysis.kind === 'ready' ? (
        <>
          <RiskBadge level={analysis.result.risk_level} size="sm" />
          {uncertain ? (
            <span
              className="text-risk-medium inline-flex items-center gap-1 text-[11px] font-medium"
              title="The model was not sure of this rating. Read the message carefully."
            >
              <CircleHelp className="size-3" aria-hidden />
              Uncertain
            </span>
          ) : null}
          <EmotionChip emotion={analysis.result.primary_emotion} size="sm" />
          {analysis.prediction.secondary_emotion ? (
            <EmotionChip emotion={analysis.prediction.secondary_emotion} size="sm" secondary />
          ) : null}
          {needsAttention(analysis) ? (
            <Badge
              variant="warning"
              className="px-1.5 py-0.5 text-[11px]"
              title={
                analysis.drift.length > 0
                  ? 'Analysed by an earlier version of the model'
                  : 'The message was edited after it was analysed'
              }
            >
              <AlertTriangle className="size-3" aria-hidden />
              {analysis.drift.length > 0 ? 'Earlier model' : 'Edited'}
            </Badge>
          ) : null}
        </>
      ) : null}

      {busy ? (
        <span
          role="status"
          className="text-primary inline-flex items-center gap-1.5 text-xs font-medium"
        >
          <Loader2 className="size-3 animate-spin" aria-hidden />
          Analysing… {elapsed}s
        </span>
      ) : analysis.kind === 'failed' || failure?.kind === 'provider' ? (
        <Badge variant="danger" className="px-1.5 py-0.5 text-[11px]">
          <AlertTriangle className="size-3" aria-hidden />
          Analysis failed
        </Badge>
      ) : analysis.kind === 'stalled' ? (
        <Badge variant="warning" className="px-1.5 py-0.5 text-[11px]">
          <AlertTriangle className="size-3" aria-hidden />
          Stalled
        </Badge>
      ) : null}
    </>
  );
}

const MAX_TAG_CHIPS_IN_ROW = 3;

export function TurnFooter({ message }: TurnSlotProps) {
  const selection = useTurnSelection();
  const { analysis, busy, canAnalyse, analyse } = useTurnState(message);

  const tags = message.tags ?? [];
  const notes = message.note_count ?? 0;
  const offerAnalyse =
    canAnalyse &&
    !busy &&
    (analysis.kind === 'unanalysed' || analysis.kind === 'stalled' || analysis.kind === 'failed');

  if (tags.length === 0 && notes === 0 && !offerAnalyse) return null;

  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 pt-0.5">
      {offerAnalyse ? (
        <Button
          type="button"
          variant="outline"
          size="sm"
          className="h-7 gap-1.5 px-2 text-xs"
          onClick={() => {
            // Select first so the inspector is already showing this turn when
            // the "Analysing…" state appears in it.
            selection?.select(message.sequence_no);
            analyse();
          }}
        >
          {analysis.kind === 'unanalysed' ? <Sparkles aria-hidden /> : <RotateCcw aria-hidden />}
          {analysis.kind === 'unanalysed' ? 'Analyse' : 'Try again'}
          <span className="sr-only"> message {message.sequence_no}</span>
        </Button>
      ) : null}

      {tags.length > 0 ? <TagChips tags={tags} limit={MAX_TAG_CHIPS_IN_ROW} size="sm" /> : null}

      {notes > 0 ? (
        <span className="text-muted-foreground inline-flex items-center gap-1 text-xs">
          <MessageSquareText className="size-3.5" aria-hidden />
          {formatNumber(notes)} {notes === 1 ? 'note' : 'notes'}
        </span>
      ) : null}
    </div>
  );
}
