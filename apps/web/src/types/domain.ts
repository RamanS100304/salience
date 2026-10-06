/**
 * Types that exist only in the UI.
 *
 * Anything the API knows about belongs in `types/api.ts`, derived from the
 * generated contract. This file is for concepts the frontend invents: view
 * models, filter state, and the shapes of props shared across features.
 */

import type { TranscriptMessage } from '@/types/api';

/** The four states every list view must render (frontend rule 3). */
export type ViewState = 'loading' | 'empty' | 'error' | 'ready';

/** URL-synced sort direction, shared by every DataTable. */
export type SortDirection = 'asc' | 'desc';

export interface SortState<TField extends string = string> {
  field: TField;
  direction: SortDirection;
}

/**
 * What a feature may hang on a transcript row without the transcript importing it.
 *
 * The transcript (`features/messages`) draws turns; the analysis workspace
 * (`features/analysis`) knows what to say about them. Invariant 11 forbids either
 * importing the other's components, so the page — which may import both — hands
 * the transcript *component references* to render in two places on every row:
 * `meta` inside the row's header line, `footer` under the text. A row given
 * neither renders exactly as it did before M5.
 */
export interface TurnSlotProps {
  message: TranscriptMessage;
}

export interface TurnSlots {
  meta?: React.ComponentType<TurnSlotProps>;
  footer?: React.ComponentType<TurnSlotProps>;
}
