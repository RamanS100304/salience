/**
 * Centralised React Query key factory.
 *
 * Keys built inline drift: one component invalidates `['persons']` while another
 * caches `['persons', 'list']`, and the refetch silently stops working. A single
 * factory makes every key a typed function call and every invalidation exact.
 */

export const queryKeys = {
  meta: {
    all: ['meta'] as const,
    vocabulary: () => [...queryKeys.meta.all, 'vocabulary'] as const,
  },
  health: {
    all: ['health'] as const,
    readiness: () => [...queryKeys.health.all, 'readiness'] as const,
  },

  /**
   * The conversation hierarchy.
   *
   * Only the transcript is genuinely cached on the client — the person and
   * session lists are rendered on the server and revalidated by their Server
   * Actions, so they need no key. The transcript is keyed by session and by
   * nothing else: it is an append-only feed with one canonical order, so there
   * is no sort or filter to vary the cache on.
   */
  transcript: {
    all: ['transcript'] as const,
    forSession: (sessionId: string) => [...queryKeys.transcript.all, sessionId] as const,
  },

  /**
   * The analysis workspace (M5b).
   *
   * None of these is a second copy of the transcript. A turn's analysis, tags
   * and note count live in the transcript cache and are patched there (ADR-046).
   * What is keyed here is the data the transcript does *not* carry: the running
   * models, one turn's prediction history, one turn's note thread, a note's
   * edit history, and the caller's tag vocabulary. Each is fetched on demand
   * and owned by whoever opens it.
   */
  analysis: {
    all: ['analysis'] as const,
    models: () => [...queryKeys.analysis.all, 'models'] as const,
    history: (messageId: string) => [...queryKeys.analysis.all, 'history', messageId] as const,
  },
  notes: {
    all: ['notes'] as const,
    thread: (messageId: string) => [...queryKeys.notes.all, 'thread', messageId] as const,
    revisions: (noteId: string) => [...queryKeys.notes.all, 'revisions', noteId] as const,
  },
  tags: {
    all: ['tags'] as const,
    vocabulary: (search: string) => [...queryKeys.tags.all, 'vocabulary', search] as const,
  },

  /**
   * Reports (M7). The list is rendered on the server and then followed here
   * while any report on it is still being made; one report is followed by the
   * dialog that asked for it. Both poll only while something is in flight.
   */
  reports: {
    all: ['reports'] as const,
    list: (page: number, pageSize: number, everyone: boolean) =>
      [...queryKeys.reports.all, 'list', page, pageSize, everyone] as const,
    detail: (reportId: string) => [...queryKeys.reports.all, 'detail', reportId] as const,
    /** The New report dialog's pickers: people by code, then one person's conversations. */
    people: (search: string) => [...queryKeys.reports.all, 'people', search] as const,
    conversations: (personId: string) =>
      [...queryKeys.reports.all, 'conversations', personId] as const,
  },

  /**
   * Search (M8). Only the command palette's quick search is a client query:
   * the search page is rendered on the server from its address (ADR-076).
   */
  search: {
    all: ['search'] as const,
    quick: (q: string) => [...queryKeys.search.all, 'quick', q] as const,
  },
} as const;
