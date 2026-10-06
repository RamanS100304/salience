'use client';

import * as React from 'react';

/**
 * Which turn of a transcript is selected.
 *
 * A context in `components/shared` rather than a prop, and rather than an
 * import between features. The transcript row (`features/messages`) has to react
 * to a selection and the inspector (`features/analysis`) has to read it, and
 * invariant 11 says neither feature imports the other's components. A server
 * page cannot pass a callback to either, so the selection is ambient: whoever
 * composes the page provides it, and a row that finds none behaves as it always
 * did — unselectable, with no extra markup.
 *
 * The selection is a turn's `sequence_no`, which is the transcript's stable
 * identity (a report in October refers to "turn 12"), and which reads well in a
 * URL.
 */
export interface TurnSelection {
  /** `null` when nothing is selected. */
  selectedSequence: number | null;
  select: (sequenceNo: number | null) => void;
}

const TurnSelectionContext = React.createContext<TurnSelection | null>(null);

export function TurnSelectionProvider({
  value,
  children,
}: {
  value: TurnSelection;
  children: React.ReactNode;
}) {
  return <TurnSelectionContext.Provider value={value}>{children}</TurnSelectionContext.Provider>;
}

/** The selection, or `null` where no workspace has provided one. */
export function useTurnSelection(): TurnSelection | null {
  return React.useContext(TurnSelectionContext);
}
