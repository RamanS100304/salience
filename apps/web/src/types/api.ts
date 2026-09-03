/**
 * Application-facing view of the API contract.
 *
 * Components import from here rather than reaching into `@salience/contracts`
 * directly, so that when a generated name is awkward, or a type needs
 * narrowing for UI use, there is one place to do it.
 */

export type {
  AcceptedResponse,
  CurrentUser,
  Emotion,
  EmotionValence,
  ErrorDetail,
  ExplanationTokenType,
  HealthResponse,
  LoginRequest,
  LoginResponse,
  Permission,
  ProblemDetail,
  ReadinessCheck,
  ReadinessResponse,
  RegisterRequest,
  RiskLevel,
  Role,
  SessionSummary,
  TokenPair,
  UserPublic,
  UserSettings,
  Vocabulary,
} from '@salience/contracts';
