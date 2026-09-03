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
} as const;
