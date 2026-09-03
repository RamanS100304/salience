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

  // M3 — Conversation manager
  //
  // `conversationSessions`, never `sessions`: `auth.sessions` above is a list of
  // refresh-token families, and the two are different things. The API's own
  // schemas carry the same prefix for the same reason.
  persons: {
    list: () => `${API_V1}/persons`,
    create: () => `${API_V1}/persons`,
    detail: (personId: string) => `${API_V1}/persons/${personId}`,
    sessions: (personId: string) => `${API_V1}/persons/${personId}/sessions`,
  },
  conversationSessions: {
    list: () => `${API_V1}/sessions`,
    create: () => `${API_V1}/sessions`,
    detail: (sessionId: string) => `${API_V1}/sessions/${sessionId}`,
    transcript: (sessionId: string) => `${API_V1}/sessions/${sessionId}/messages`,
    appendMessage: (sessionId: string) => `${API_V1}/sessions/${sessionId}/messages`,
    // A colon action rather than a nested resource (§5.1): importing is not a
    // second collection of messages, it is a different way of writing the one
    // that already exists.
    importMessages: (sessionId: string) => `${API_V1}/sessions/${sessionId}/messages:bulk`,
  },
  messages: {
    detail: (messageId: string) => `${API_V1}/messages/${messageId}`,
  },
} as const;

export type EndpointBuilder = typeof endpoints;
