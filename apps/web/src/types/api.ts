/**
 * Application-facing view of the API contract.
 *
 * Components import from here rather than reaching into `@salience/contracts`
 * directly, so that when a generated name is awkward, or a type needs
 * narrowing for UI use, there is one place to do it.
 *
 * `SortDirection` is deliberately absent even though the contract exports one.
 * `types/domain.ts` already defines the identical union for `DataTable`, and a
 * module that imported both would have two names for one concept and no way to
 * tell which a given prop meant.
 */

export type {
  AcceptedResponse,
  AgeBand,
  ConversationSession,
  ConversationSessionCreate,
  ConversationSessionPage,
  ConversationSessionSort,
  ConversationSessionUpdate,
  CurrentUser,
  CursorMeta,
  Emotion,
  EmotionValence,
  ErrorDetail,
  ExplanationTokenType,
  HealthResponse,
  LoginRequest,
  LoginResponse,
  Message,
  MessageBulkCreate,
  MessageBulkResult,
  MessageCreate,
  MessageUpdate,
  PageMeta,
  Permission,
  Person,
  PersonCreate,
  PersonPage,
  PersonSort,
  PersonUpdate,
  ProblemDetail,
  ReadinessCheck,
  ReadinessResponse,
  RegisterRequest,
  RiskLevel,
  Role,
  SessionChannel,
  SessionStatus,
  SessionSummary,
  Speaker,
  TokenPair,
  TranscriptPage,
  UserPublic,
  UserSettings,
  Vocabulary,
} from '@salience/contracts';
