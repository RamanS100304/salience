/**
 * Application-facing view of the API contract.
 *
 * Components import from here rather than reaching into `@pulseai/contracts`
 * directly, so that when a generated name is awkward, or a type needs
 * narrowing for UI use, there is one place to do it.
 */

export type {
  Emotion,
  EmotionValence,
  ErrorDetail,
  ExplanationTokenType,
  HealthResponse,
  ProblemDetail,
  ReadinessCheck,
  ReadinessResponse,
  RiskLevel,
  Vocabulary,
} from '@pulseai/contracts';
