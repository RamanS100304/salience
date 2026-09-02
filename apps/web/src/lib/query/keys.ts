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
} as const;
