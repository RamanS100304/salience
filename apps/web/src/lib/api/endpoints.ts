/**
 * Typed path builders.
 *
 * String paths get assembled in three places and misspelled in one of them.
 * Building them here means a renamed route is a compile error, and it keeps the
 * API surface visible in a single file as it grows module by module.
 */

export const API_V1 = '/api/v1' as const;

export const endpoints = {
  // M0 — Foundation
  health: () => `${API_V1}/health`,
  readiness: () => `${API_V1}/health/ready`,
  vocabulary: () => `${API_V1}/meta/vocabulary`,

  // M1 — Authentication & RBAC
  auth: {
    register: () => `${API_V1}/auth/register`,
    login: () => `${API_V1}/auth/login`,
    refresh: () => `${API_V1}/auth/refresh`,
    logout: () => `${API_V1}/auth/logout`,
    forgotPassword: () => `${API_V1}/auth/forgot-password`,
    resetPassword: () => `${API_V1}/auth/reset-password`,
    changePassword: () => `${API_V1}/auth/change-password`,
    me: () => `${API_V1}/auth/me`,
    sessions: () => `${API_V1}/auth/sessions`,
    session: (id: string) => `${API_V1}/auth/sessions/${id}`,
  },
  users: {
    list: () => `${API_V1}/users`,
  },
} as const;

export type EndpointBuilder = typeof endpoints;
