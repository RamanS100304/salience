import type {
  ActiveModels,
  AnalysisResult,
  AppliedTag,
  ModelVersion,
  Prediction,
  PredictionModels,
  TranscriptMessage,
  TranscriptPage,
} from '@/types/api';

import type { TranscriptData } from '@/features/messages/cache';

/**
 * Builders for the tests in this feature. Not imported by application code.
 *
 * Each takes overrides over a complete, valid default, so a test states only
 * the field it is about.
 */

export const T0 = '2026-03-01T10:00:00.000Z';
export const T1 = '2026-03-01T10:05:00.000Z';
export const T2 = '2026-03-01T10:10:00.000Z';

export function modelVersion(
  kind: ModelVersion['kind'],
  overrides: Partial<ModelVersion> = {},
): ModelVersion {
  return {
    id: `mv-${kind.toLowerCase()}`,
    kind,
    provider: 'mock',
    name: `mock-${kind.toLowerCase()}`,
    version: '1.0.0',
    is_active: true,
    metrics: {},
    created_at: T0,
    ...overrides,
  };
}

export function predictionModels(overrides: Partial<PredictionModels> = {}): PredictionModels {
  return {
    distress: modelVersion('DISTRESS'),
    emotion: modelVersion('EMOTION'),
    explainability: modelVersion('EXPLAINABILITY'),
    ...overrides,
  };
}

export function activeModels(overrides: Partial<ActiveModels> = {}): ActiveModels {
  const component = (kind: 'distress' | 'emotion' | 'explainability') => ({
    kind: kind.toUpperCase() as 'DISTRESS' | 'EMOTION' | 'EXPLAINABILITY',
    model_version_id: `mv-${kind.toLowerCase()}`,
    provider: 'mock',
    name: `mock-${kind.toLowerCase()}`,
    version: '1.0.0',
  });
  return {
    provider: 'mock',
    distress: component('distress'),
    emotion: component('emotion'),
    explainability: component('explainability'),
    ...overrides,
  };
}

export function analysisResult(overrides: Partial<AnalysisResult> = {}): AnalysisResult {
  return {
    risk_level: 'High',
    risk_confidence: 0.95,
    primary_emotion: 'Despair',
    emotion_confidence: 0.88,
    explainability: [
      { word: 'trapped', weight: 0.85, type: 'risk_driver' },
      { word: 'exhausted', weight: 0.6, type: 'risk_driver' },
    ],
    ...overrides,
  };
}

export function prediction(overrides: Partial<Prediction> = {}): Prediction {
  return {
    id: 'p-1',
    message_id: 'm-1',
    status: 'COMPLETED',
    created_at: T1,
    completed_at: T1,
    latency_ms: 2100,
    error: null,
    models: predictionModels(),
    result: analysisResult(),
    ...overrides,
  };
}

export function appliedTag(overrides: Partial<AppliedTag> = {}): AppliedTag {
  return {
    id: 't-1',
    name: 'follow-up',
    color: 'BLUE',
    tagged_at: T1,
    tagged_by: { id: 'u-1', full_name: 'Asha Rao', role: 'REVIEWER' },
    ...overrides,
  };
}

export function message(overrides: Partial<TranscriptMessage> = {}): TranscriptMessage {
  return {
    id: 'm-1',
    session_id: 's-1',
    sequence_no: 1,
    speaker: 'SUBJECT',
    content: 'I feel trapped and exhausted.',
    sent_at: T0,
    created_at: T0,
    updated_at: T0,
    ...overrides,
  };
}

export function transcript(...pages: TranscriptMessage[][]): TranscriptData {
  const built: TranscriptPage[] = pages.map((items, index) => ({
    items,
    meta: {
      has_more: index < pages.length - 1,
      limit: 50,
      next_cursor: index < pages.length - 1 ? `cursor-${index + 1}` : null,
    },
  }));
  return {
    pages: built,
    pageParams: built.map((_, index) => (index === 0 ? null : `cursor-${index}`)),
  };
}
