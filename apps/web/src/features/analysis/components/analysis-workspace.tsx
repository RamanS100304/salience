'use client';

import * as React from 'react';

import { TurnSelectionProvider } from '@/components/shared/turn-selection';
import { Sheet, SheetContent, SheetDescription, SheetTitle } from '@/components/ui/sheet';
import { isOptimistic } from '@/features/messages/api';
import { useTranscript } from '@/features/messages/hooks/use-transcript';
import { useHotkey } from '@/hooks/use-hotkey';
import { useMediaQuery } from '@/hooks/use-media-query';
import { cn } from '@/lib/utils';
import type { ConversationSession, TranscriptPage } from '@/types/api';

import {
  AnalysisProvider,
  type AnalysisContextValue,
  type Viewer,
  viewerAnnotator,
} from '../context';
import { useActiveModels } from '../hooks/use-active-models';
import { useAnalyseConversation } from '../hooks/use-analyse-conversation';
import { useAnalyseMessage } from '../hooks/use-analyse-message';
import { useNow } from '../hooks/use-now';
import { useRunningPoll } from '../hooks/use-running-poll';
import { useSelectedTurn } from '../hooks/use-selected-turn';
import { useSetMessageTags } from '../hooks/use-tags';
import { stepSequence } from '../selection';
import { hasRunningAnalysis, summariseTurns } from '../status';
import { AnalysisToolbar } from './analysis-toolbar';
import { InspectorFinding, InspectorIdle, InspectorMissing } from './inspector-states';
import { TurnInspector } from './turn-inspector';

/**
 * The analysis workspace: the transcript on one side, the selected turn on the
 * other.
 *
 * It owns everything the two halves share — which turn is selected, who is
 * looking, which analyses are running — and nothing they do not. The transcript
 * itself is `children`, composed by the page (frontend invariant 11): this
 * component renders it without importing it, and the rows reach the selection and
 * the analysis state through the two contexts it provides.
 *
 * It reads the transcript through the same `useTranscript` as the transcript does.
 * Same key, so the same cache entry: there is no second copy of the turns
 * (ADR-031), only a second observer of one.
 *
 * ## Layout
 *
 * Two columns from `lg`, filling the height the page gives them. The window does
 * not scroll: the transcript and the inspector each scroll in their own column,
 * so there is exactly one scroll bar beside each. (Until the M6 review the page
 * scrolled and the inspector was sticky with its own scroll, which put two scroll
 * bars side by side.) Below `lg` there is no room for two columns, so the
 * inspector is a sheet that opens over the page when a turn is selected.
 */

/** Anything modal or menu-like that should keep the key press for itself. */
const KEY_CAPTURE = '[role="dialog"], [role="menu"], [role="listbox"], [role="alertdialog"]';

function keyBelongsToOverlay(): boolean {
  return document.querySelector(KEY_CAPTURE) !== null;
}

interface AnalysisWorkspaceProps {
  session: ConversationSession;
  /** The first slice, already fetched on the server — the same one the transcript gets. */
  initialPage: TranscriptPage;
  viewer: Viewer;
  /** The decision-support notice as the API words it. */
  disclaimer?: string;
  /** The viewer's high-risk threshold, from their settings. */
  riskThreshold: number;
  /** The transcript, composed by the page. */
  children: React.ReactNode;
}

export function AnalysisWorkspace({
  session,
  initialPage,
  viewer,
  disclaimer,
  riskThreshold,
  children,
}: AnalysisWorkspaceProps) {
  const transcript = useTranscript(session.id, initialPage);
  const { hasNextPage, isFetchingNextPage, fetchNextPage } = transcript;
  const messages = React.useMemo(
    () => transcript.messages.filter((message) => !isOptimistic(message)),
    [transcript.messages],
  );

  const models = useActiveModels();
  const runs = useAnalyseMessage(session.id);
  const conversation = useAnalyseConversation(session.id);
  const annotator = React.useMemo(() => viewerAnnotator(viewer), [viewer]);
  const tagging = useSetMessageTags(session.id, annotator);

  // The clock only runs while there is something to time.
  const hasPending = messages.some((message) => message.analysis?.status === 'PENDING');
  const busyHere = runs.running.size > 0 || conversation.run.phase === 'running';
  const now = useNow(hasPending || busyHere);

  // A `PENDING` row this tab is not producing belongs to someone else (or to a
  // request of ours that timed out): poll for it. Never while this tab is the
  // one doing the work — its own responses patch the cache directly.
  useRunningPoll(session.id, !busyHere && hasRunningAnalysis(messages, now));

  const { sequence, select } = useSelectedTurn();
  const sequences = React.useMemo(() => messages.map((message) => message.sequence_no), [messages]);
  const selected = React.useMemo(
    () =>
      sequence === null
        ? null
        : (messages.find((message) => message.sequence_no === sequence) ?? null),
    [messages, sequence],
  );

  // A link can point past what has loaded. Read forward, a slice at a time, only
  // until the requested turn is in — not the whole conversation.
  const lastLoaded = sequences.at(-1) ?? 0;
  const finding = sequence !== null && selected === null && hasNextPage && lastLoaded < sequence;
  React.useEffect(() => {
    if (finding && !isFetchingNextPage) void fetchNextPage();
  }, [finding, isFetchingNextPage, fetchNextPage]);

  const isDesktop = useMediaQuery('(min-width: 1024px)');

  const step = React.useCallback(
    (direction: 1 | -1) => {
      const next = stepSequence(sequences, sequence, direction);
      if (next !== null) select(next);
    },
    [sequences, sequence, select],
  );

  useHotkey('j', () => !keyBelongsToOverlay() && step(1));
  useHotkey('k', () => !keyBelongsToOverlay() && step(-1));
  // On a phone the sheet closes itself on Escape; this is the desktop pane's.
  useHotkey('Escape', () => !keyBelongsToOverlay() && select(null), {
    enabled: isDesktop && sequence !== null,
  });

  const canAnalyse = viewer.permissions.includes('analysis:run');
  const context = React.useMemo<AnalysisContextValue>(
    () => ({
      sessionId: session.id,
      viewer,
      annotator,
      canAnalyse,
      activeModels: models.data,
      now,
      runs,
      tagging,
      disclaimer,
      riskThreshold,
      showTechnical: canAnalyse,
    }),
    [
      session.id,
      viewer,
      annotator,
      canAnalyse,
      models.data,
      now,
      runs,
      tagging,
      disclaimer,
      riskThreshold,
    ],
  );

  const selection = React.useMemo(
    () => ({ selectedSequence: sequence, select }),
    [sequence, select],
  );

  const summary = React.useMemo(
    () => summariseTurns(messages, models.data, now, riskThreshold),
    [messages, models.data, now, riskThreshold],
  );

  const position = selected ? sequences.indexOf(selected.sequence_no) : -1;

  const inspector =
    selected !== null ? (
      <TurnInspector
        message={selected}
        onStep={step}
        canStepBack={position > 0}
        canStepForward={position !== -1 && position < sequences.length - 1}
        onClose={isDesktop ? () => select(null) : undefined}
      />
    ) : sequence !== null ? (
      finding || isFetchingNextPage ? (
        <InspectorFinding sequence={sequence} />
      ) : (
        <InspectorMissing sequence={sequence} onClear={() => select(null)} />
      )
    ) : (
      <InspectorIdle />
    );

  return (
    <AnalysisProvider value={context}>
      <TurnSelectionProvider value={selection}>
        <div className="space-y-6 lg:flex lg:min-h-0 lg:flex-1 lg:flex-col lg:gap-4 lg:space-y-0">
          <AnalysisToolbar
            summary={summary}
            allLoaded={!hasNextPage}
            controls={conversation}
            sessionStatus={session.status}
          />

          <div className="lg:grid lg:min-h-0 lg:flex-1 lg:grid-cols-[minmax(0,1fr)_26rem] lg:grid-rows-[minmax(0,1fr)] lg:gap-6 xl:grid-cols-[minmax(0,1fr)_30rem]">
            <div className="min-w-0 lg:flex lg:min-h-0 lg:flex-col">{children}</div>

            {/* The column is always in the markup so the transcript's width does
                not change when the page hydrates; its contents mount only on a
                wide screen, so the inspector never exists twice. */}
            {/* `overflow-clip`, not `overflow-hidden`: a hidden box is still a scroll
                container, and focusing a control inside it (the tag search, the
                note box) can scroll it by a few pixels and push the header out of
                sight. Only the body, below the header, is meant to scroll. */}
            <aside
              aria-label="Message inspector"
              className={cn(
                'border-border bg-surface/40 hidden min-h-0 flex-col overflow-clip rounded-xl border lg:flex',
              )}
            >
              {isDesktop ? (
                inspector
              ) : sequence !== null ? (
                <InspectorFinding sequence={sequence} />
              ) : (
                <InspectorIdle />
              )}
            </aside>
          </div>
        </div>

        {!isDesktop ? (
          <Sheet open={sequence !== null} onOpenChange={(open) => !open && select(null)}>
            <SheetContent
              side="right"
              closeLabel="Close inspector"
              className="w-[min(30rem,100vw)] max-w-none"
            >
              <SheetTitle className="sr-only">
                {sequence !== null ? `Message ${sequence}` : 'Message inspector'}
              </SheetTitle>
              <SheetDescription className="sr-only">
                The analysis, notes and tags for the selected message.
              </SheetDescription>
              {inspector}
            </SheetContent>
          </Sheet>
        ) : null}
      </TurnSelectionProvider>
    </AnalysisProvider>
  );
}
