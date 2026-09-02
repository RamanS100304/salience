/**
 * Typed path builders.
 *
 * String paths get assembled in three places and misspelled in one of them.
 * Building them here means a renamed route is a compile error, and it keeps the
 * API surface visible in a single file as it grows module by module.
 */

export const API_V1 = '/api/v1' as const;

export const endpoints = {
  health: () => `${API_V1}/health`,
  readiness: () => `${API_V1}/health/ready`,
  vocabulary: () => `${API_V1}/meta/vocabulary`,
} as const;

export type EndpointBuilder = typeof endpoints;
