/**
 * PulseAI API contract.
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
