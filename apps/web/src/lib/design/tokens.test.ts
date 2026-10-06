import { describe, expect, it } from 'vitest';

import {
  EMOTION_CHART_COLORS,
  EMOTION_ORDER,
  EMOTION_TOKENS,
  RISK_ORDER,
  RISK_TOKENS,
  TAG_COLOR_ORDER,
  TAG_TOKENS,
} from '@/lib/design/tokens';

describe('design tokens', () => {
  it('covers every emotion in the frozen vocabulary', () => {
    // Record<Emotion, …> makes this a compile-time guarantee; the runtime check
    // catches the case where the generated union silently widens to `string`.
    expect(Object.keys(EMOTION_TOKENS)).toHaveLength(8);
  });

  it('orders every emotion exactly once', () => {
    expect([...EMOTION_ORDER].sort()).toEqual(Object.keys(EMOTION_TOKENS).sort());
    expect(new Set(EMOTION_ORDER).size).toBe(EMOTION_ORDER.length);
  });

  it('assigns a distinct hue to every emotion', () => {
    const hexes = Object.values(EMOTION_TOKENS).map((token) => token.hex);
    expect(new Set(hexes).size).toBe(hexes.length);
  });

  it('exposes chart colours in the declared order', () => {
    expect(EMOTION_CHART_COLORS).toHaveLength(EMOTION_ORDER.length);
    expect(EMOTION_CHART_COLORS[0]).toBe(EMOTION_TOKENS.Despair.hex);
  });

  it('orders risk from most to least severe', () => {
    expect(RISK_ORDER.map((level) => RISK_TOKENS[level].score)).toEqual([3, 2, 1]);
  });

  it('keeps risk scores in step with the API ordinal encoding', () => {
    expect(RISK_TOKENS.Low.score).toBe(1);
    expect(RISK_TOKENS.Medium.score).toBe(2);
    expect(RISK_TOKENS.High.score).toBe(3);
  });

  it('gives every token a text label, because colour alone never encodes meaning', () => {
    for (const token of [...Object.values(EMOTION_TOKENS), ...Object.values(RISK_TOKENS)]) {
      expect(token.label.length).toBeGreaterThan(0);
    }
  });

  it('gives every tag slot a hue of its own, and none of them is a risk or emotion hue', () => {
    expect(Object.keys(TAG_TOKENS)).toHaveLength(8);
    expect([...TAG_COLOR_ORDER].sort()).toEqual(Object.keys(TAG_TOKENS).sort());
    expect(new Set(TAG_COLOR_ORDER).size).toBe(TAG_COLOR_ORDER.length);

    const hexes = Object.values(TAG_TOKENS).map((token) => token.hex);
    expect(new Set(hexes).size).toBe(hexes.length);

    // Red is risk's. A tag that looked like a risk level would read as a prediction.
    for (const reserved of [RISK_TOKENS.High.hex, EMOTION_TOKENS.Anger.hex]) {
      expect(hexes).not.toContain(reserved);
    }
  });
});
