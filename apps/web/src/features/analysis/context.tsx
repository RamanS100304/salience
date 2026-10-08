'use client';

import * as React from 'react';

import type { ActiveModels, Annotator, Permission, Role } from '@/types/api';

import type { TurnRuns } from './hooks/use-analyse-message';
import type { useSetMessageTags } from './hooks/use-tags';

/**
 * What every analysis component needs to know about the workspace around it.
 *
 * The timeline rows and the inspector are rendered in different places —
 * the rows by the transcript, the inspector by the workspace — and a row is
 * drawn once per turn. Threading these through props would mean the transcript
 * knowing about analysis; a context lets the workspace provide them once and any
 * analysis component read what it needs (invariant 11 keeps the features apart).
 *
 * Only what changes the answer is here: who is looking, what they may do, which
 * models are running, the clock, and which analyses this tab has in flight.
 */

/** The signed-in user, trimmed to what the workspace needs. No email, no tokens. */
export interface Viewer {
  readonly id: string;
  readonly fullName: string;
  readonly role: Role;
  readonly permissions: readonly Permission[];
}

export interface AnalysisContextValue {
  readonly sessionId: string;
  readonly viewer: Viewer;
  /** The viewer as the API names an author — what an optimistic tag is attributed to. */
  readonly annotator: Annotator;
  /** `analysis:run`. A Reviewer can annotate but not analyse. */
  readonly canAnalyse: boolean;
  /** Running models, or `undefined` while unknown (or for a role that may not read them). */
  readonly activeModels: ActiveModels | undefined;
  /** `Date.now()` once mounted, `0` before; ticks only while something is running. */
  readonly now: number;
  readonly runs: TurnRuns;
  /**
   * Applying and removing the viewer's tags. Held by the workspace rather than the
   * tag section so a save still in flight is not lost when the inspector moves to
   * another turn.
   */
  readonly tagging: ReturnType<typeof useSetMessageTags>;
  /** The notice as the API words it; the constant is used when absent. */
  readonly disclaimer: string | undefined;
  /** The reader's high-risk threshold: below it a risk rating is shown as uncertain. */
  readonly riskThreshold: number;
  /**
   * Whether the viewer is offered "Technical details" — confidences, word
   * weights, model versions, analysis history (M6 review). The people who run
   * the models (`analysis:run`) need them to judge the models; the default view
   * is the clinical one. A presentation choice, not access control: the same
   * figures are in every role's API responses.
   */
  readonly showTechnical: boolean;
}

const AnalysisContext = React.createContext<AnalysisContextValue | null>(null);

export function AnalysisProvider({
  value,
  children,
}: {
  value: AnalysisContextValue;
  children: React.ReactNode;
}) {
  return <AnalysisContext.Provider value={value}>{children}</AnalysisContext.Provider>;
}

export function useAnalysis(): AnalysisContextValue {
  const context = React.useContext(AnalysisContext);
  if (!context) {
    throw new Error('useAnalysis must be used inside <AnalysisWorkspace>.');
  }
  return context;
}

export function viewerAnnotator(viewer: Viewer): Annotator {
  return { id: viewer.id, full_name: viewer.fullName, role: viewer.role };
}
