/**
 * Salience API contract.
 *
 * Everything in `./generated` is produced from the FastAPI OpenAPI schema by
 * `pnpm generate:types` and must never be edited by hand. This file is the
 * hand-written surface: it gives the raw generated shapes names that read well
 * at the call site, and it is the only thing application code should import.
 *
 * Deriving the aliases from the generated types rather than restating them is
 * the point. If the backend renames a field or adds an emotion, the alias moves
 * with it and every consumer fails to compile — which is exactly when you want
 * to find out (ADR-012).
 */

import type { components, operations, paths } from './generated/api';

export type { components, operations, paths };

/** Every named schema in the API, keyed by its Pydantic model name. */
export type Schemas = components['schemas'];

// ---------------------------------------------------------------- vocabulary
export type Vocabulary = Schemas['VocabularyResponse'];

/**
 * The eight approved emotion labels (ADR-015), as a closed union.
 *
 * Because this is derived from the schema, a palette or a switch statement that
 * fails to handle a new emotion becomes a compile error rather than a blank
 * slice in a chart.
 */
export type Emotion = NonNullable<Vocabulary['emotions']>[number];

export type RiskLevel = NonNullable<Vocabulary['risk_levels']>[number];

export type ExplanationTokenType = NonNullable<Vocabulary['token_types']>[number];

export type EmotionValence = 'negative' | 'neutral' | 'positive';

// --------------------------------------------------------------------- health
export type HealthResponse = Schemas['HealthResponse'];
export type ReadinessResponse = Schemas['ReadinessResponse'];
export type ReadinessCheck = Schemas['ReadinessCheck'];

// --------------------------------------------------------------------- errors
/** RFC 9457 Problem Details — the only error shape the API returns. */
export type ProblemDetail = Schemas['ProblemDetail'];
export type ErrorDetail = Schemas['ErrorDetail'];

// ------------------------------------------------------------------- auth
export type Role = Schemas['Role'];
export type Permission = Schemas['Permission'];

export type UserPublic = Schemas['UserPublic'];
export type CurrentUser = Schemas['CurrentUser'];
export type UserSettings = Schemas['UserSettingsRead'];

export type LoginRequest = Schemas['LoginRequest'];
export type LoginResponse = Schemas['LoginResponse'];
export type RegisterRequest = Schemas['RegisterRequest'];
export type TokenPair = Schemas['TokenPair'];
export type SessionSummary = Schemas['SessionSummary'];
export type AcceptedResponse = Schemas['AcceptedResponse'];

// ------------------------------------------------- M3: the conversation model
//
// Named after the domain rather than after the generated component, because the
// generated names carry FastAPI's generic mangling — `Page_PersonRead_` is not
// something anyone should have to type at a call site.
//
// `SessionSummary` above is an *authentication* session. Everything here is a
// *conversation* session, and the names keep that distinction visible.

export type AgeBand = Schemas['AgeBand'];
export type SessionChannel = Schemas['SessionChannel'];
export type SessionStatus = Schemas['SessionStatus'];
export type Speaker = Schemas['Speaker'];

export type PersonSort = Schemas['PersonSort'];
export type ConversationSessionSort = Schemas['SessionSort'];
export type SortDirection = Schemas['SortDirection'];

export type Person = Schemas['PersonRead'];
export type PersonCreate = Schemas['PersonCreate'];
export type PersonUpdate = Schemas['PersonUpdate'];

export type ConversationSession = Schemas['ConversationSessionRead'];
export type ConversationSessionCreate = Schemas['ConversationSessionCreate'];
export type ConversationSessionUpdate = Schemas['ConversationSessionUpdate'];

export type Message = Schemas['MessageRead'];
export type MessageCreate = Schemas['MessageCreate'];
export type MessageUpdate = Schemas['MessageUpdate'];
export type MessageBulkCreate = Schemas['MessageBulkCreate'];
export type MessageBulkResult = Schemas['MessageBulkResult'];

// ------------------------------------------------------------------ envelopes
export type PageMeta = Schemas['PageMeta'];
export type CursorMeta = Schemas['CursorMeta'];

export type PersonPage = Schemas['Page_PersonRead_'];
export type ConversationSessionPage = Schemas['Page_ConversationSessionRead_'];
export type UserPage = Schemas['Page_UserPublic_'];

/** A transcript slice. Cursor-paginated, because a conversation is append-only. */
export type TranscriptPage = Schemas['CursorPage_MessageRead_'];
