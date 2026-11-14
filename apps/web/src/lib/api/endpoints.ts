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
    // M4: re-analyse a whole conversation, a bounded batch per call (ADR-043).
    analyze: (sessionId: string) => `${API_V1}/sessions/${sessionId}:analyze`,
  },
  messages: {
    detail: (messageId: string) => `${API_V1}/messages/${messageId}`,
    // M4 — analysis
    analyze: (messageId: string) => `${API_V1}/messages/${messageId}:analyze`,
    predictions: (messageId: string) => `${API_V1}/messages/${messageId}/predictions`,
    // M5a — annotation
    notes: (messageId: string) => `${API_V1}/messages/${messageId}/notes`,
    tags: (messageId: string) => `${API_V1}/messages/${messageId}/tags`,
  },

  // M4 — the running models, compared against a prediction's own to find stale ones
  models: {
    active: () => `${API_V1}/models`,
    // M9 — what the running provider says about them, for Model information
    information: () => `${API_V1}/models/information`,
  },

  // M5a — annotation
  notes: {
    detail: (noteId: string) => `${API_V1}/notes/${noteId}`,
    revisions: (noteId: string) => `${API_V1}/notes/${noteId}/revisions`,
  },
  tags: {
    list: () => `${API_V1}/tags`,
    create: () => `${API_V1}/tags`,
  },

  // M6 — analytics: three reads, each one statement over the caller's scope (ADR-054)
  analytics: {
    overview: () => `${API_V1}/analytics/overview`,
    person: (personId: string) => `${API_V1}/analytics/persons/${personId}`,
    session: (sessionId: string) => `${API_V1}/analytics/sessions/${sessionId}`,
  },

  // M7 — reports: asked for (202), made after the response, then downloaded (ADR-067);
  // erased one at a time (DELETE detail) or all of the caller's at once (ADR-075)
  reports: {
    list: () => `${API_V1}/reports`,
    create: () => `${API_V1}/reports`,
    detail: (reportId: string) => `${API_V1}/reports/${reportId}`,
    download: (reportId: string) => `${API_V1}/reports/${reportId}/download`,
    clear: () => `${API_V1}/reports:clear`,
  },

  // M8 — search: the palette, the page and its facet values, each one statement (ADR-076)
  search: {
    quick: () => `${API_V1}/search`,
    messages: () => `${API_V1}/search/messages`,
    facets: () => `${API_V1}/search/facets`,
  },

  // The audit viewer: the trail a page at a time, and whom its "who" filter offers;
  // Admin only, read-only (ADR-082)
  auditLogs: {
    list: () => `${API_V1}/audit-logs`,
    actors: () => `${API_V1}/audit-logs/actors`,
  },
} as const;

export type EndpointBuilder = typeof endpoints;
