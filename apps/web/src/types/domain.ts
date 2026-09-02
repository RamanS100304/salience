/**
 * Types that exist only in the UI.
 *
 * Anything the API knows about belongs in `types/api.ts`, derived from the
 * generated contract. This file is for concepts the frontend invents: view
 * models, filter state, and the shapes of props shared across features.
 */

/** The four states every list view must render (frontend rule 3). */
export type ViewState = 'loading' | 'empty' | 'error' | 'ready';

/** URL-synced sort direction, shared by every DataTable. */
export type SortDirection = 'asc' | 'desc';

export interface SortState<TField extends string = string> {
  field: TField;
  direction: SortDirection;
}
