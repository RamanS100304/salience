import { describe, expect, it } from 'vitest';

import { describeModel, modelDrift, textEditedSince } from './staleness';
import { T0, T1, T2, activeModels, modelVersion, predictionModels } from './test-support';

describe('modelDrift', () => {
  it('is empty when every model matches', () => {
    expect(modelDrift(predictionModels(), activeModels())).toEqual([]);
  });

  it('is empty while the running models are still unknown', () => {
    const old = predictionModels({ emotion: modelVersion('EMOTION', { version: '0.1.0' }) });
    expect(modelDrift(old, undefined)).toEqual([]);
  });

  it('names each slot whose version changed, in display order', () => {
    const old = predictionModels({
      emotion: modelVersion('EMOTION', { version: '0.1.0' }),
      distress: modelVersion('DISTRESS', { version: '0.1.0' }),
    });
    const drift = modelDrift(old, activeModels());
    expect(drift.map((entry) => entry.slot)).toEqual(['distress', 'emotion']);
    expect(describeModel(drift[0]!.used)).toBe('mock-distress 0.1.0');
    expect(describeModel(drift[0]!.running)).toBe('mock-distress 1.0.0');
  });

  it('notices a changed name even when the version string is the same', () => {
    const old = predictionModels({
      explainability: modelVersion('EXPLAINABILITY', { name: 'lime' }),
    });
    expect(modelDrift(old, activeModels()).map((entry) => entry.slot)).toEqual(['explainability']);
  });

  it('ignores the row id and the provider', () => {
    const old = predictionModels({
      distress: modelVersion('DISTRESS', { id: 'another-row', provider: 'other' }),
    });
    expect(modelDrift(old, activeModels())).toEqual([]);
  });
});

describe('textEditedSince', () => {
  it('is false for a message untouched since the attempt began', () => {
    expect(textEditedSince({ updated_at: T0 }, { created_at: T1 })).toBe(false);
  });

  it('is true once the message row was written after the attempt began', () => {
    expect(textEditedSince({ updated_at: T2 }, { created_at: T1 })).toBe(true);
  });

  it('is false when a timestamp does not parse', () => {
    expect(textEditedSince({ updated_at: 'nonsense' }, { created_at: T1 })).toBe(false);
  });
});
