'use client';

import { ChevronDown, ChevronUp, X } from 'lucide-react';
import * as React from 'react';

import { DisclaimerBanner } from '@/components/shared/disclaimer-banner';
import { SpeakerBadge } from '@/components/shared/speaker-badge';
import { Button } from '@/components/ui/button';
import { Separator } from '@/components/ui/separator';
import { useReaderTimeZone } from '@/components/layout/reader-time-zone';
import { formatDateTime } from '@/lib/format';
import type { TranscriptMessage } from '@/types/api';

import { useAnalysis } from '../context';
import { AnalysisPanel } from './analysis-panel';
import { NotesSection } from './notes-section';
import { TagsSection } from './tags-section';

/**
 * Everything about one selected message, in one column.
 *
 * Stacked sections rather than tabs: a reviewer reading a turn wants the result,
 * the words behind it, and what colleagues said about it together, and a tab
 * hides two of the three at any moment. Order is what to read first — the
 * finding, then the people's response to it.
 *
 * The body is keyed by the turn so a section's own state (an open history list,
 * a half-typed note, the highlighted word) belongs to one turn and does not leak
 * onto the next.
 */
interface TurnInspectorProps {
  message: TranscriptMessage;
  onStep: (direction: 1 | -1) => void;
  canStepBack: boolean;
  canStepForward: boolean;
  /** Present on desktop; the mobile sheet draws its own close control. */
  onClose?: () => void;
}

export function TurnInspector({
  message,
  onStep,
  canStepBack,
  canStepForward,
  onClose,
}: TurnInspectorProps) {
  const timeZone = useReaderTimeZone();
  const { disclaimer } = useAnalysis();

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <header className="border-border flex items-center gap-2 border-b px-4 py-3 pr-12 lg:pr-4">
        <div className="min-w-0 flex-1">
          <h2 className="flex flex-wrap items-center gap-2 text-sm font-medium">
            Message <span className="font-mono tabular-nums">{message.sequence_no}</span>
            <SpeakerBadge speaker={message.speaker} />
          </h2>
          <time dateTime={message.sent_at} className="text-muted-foreground text-xs">
            {formatDateTime(message.sent_at, timeZone)}
          </time>
        </div>

        <div className="flex items-center">
          <Button
            variant="ghost"
            size="icon"
            className="size-8"
            onClick={() => onStep(-1)}
            disabled={!canStepBack}
            aria-keyshortcuts="k"
          >
            <ChevronUp aria-hidden />
            <span className="sr-only">Previous message</span>
          </Button>
          <Button
            variant="ghost"
            size="icon"
            className="size-8"
            onClick={() => onStep(1)}
            disabled={!canStepForward}
            aria-keyshortcuts="j"
          >
            <ChevronDown aria-hidden />
            <span className="sr-only">Next message</span>
          </Button>
          {onClose ? (
            <Button variant="ghost" size="icon" className="size-8" onClick={onClose}>
              <X aria-hidden />
              <span className="sr-only">Close inspector</span>
            </Button>
          ) : null}
        </div>
      </header>

      <div key={message.id} className="relative min-h-0 flex-1 space-y-5 overflow-y-auto px-4 py-4">
        <AnalysisPanel message={message} />
        <Separator />
        <TagsSection message={message} />
        <Separator />
        <NotesSection message={message} />
        {/* On a wide screen the toolbar's notice is always in view beside this
            column (the page no longer scrolls), so a second copy here was only
            clutter. The phone sheet covers the toolbar, so it keeps one. */}
        <DisclaimerBanner text={disclaimer} className="text-xs lg:hidden" />
      </div>
    </div>
  );
}
