import { describe, expect, it } from 'vitest';

import { EMOTION_UNCERTAIN_BELOW, certainty } from './certainty';

describe('certainty', () => {
  it('marks risk uncertain below the reader’s threshold, and not at it', () => {
    expect(certainty({ risk_confidence: 0.69, emotion_confidence: 0.9 }, 0.7).riskUncertain).toBe(
      true,
    );
    // At the threshold a High rating counts as high risk in the figures, so the
    // transcript must not call it uncertain.
    expect(certainty({ risk_confidence: 0.7, emotion_confidence: 0.9 }, 0.7).riskUncertain).toBe(
      false,
    );
  });

  it('follows the reader’s own threshold', () => {
    const result = { risk_confidence: 0.8, emotion_confidence: 0.9 };
    expect(certainty(result, 0.7).riskUncertain).toBe(false);
    expect(certainty(result, 0.85).riskUncertain).toBe(true);
  });

  it('marks an emotion uncertain below one half, whatever the risk threshold', () => {
    expect(EMOTION_UNCERTAIN_BELOW).toBe(0.5);
    expect(certainty({ risk_confidence: 1, emotion_confidence: 0.49 }, 0.7).emotionUncertain).toBe(
      true,
    );
    expect(certainty({ risk_confidence: 1, emotion_confidence: 0.5 }, 0.99).emotionUncertain).toBe(
      false,
    );
  });
});
