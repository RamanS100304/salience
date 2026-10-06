import { describe, expect, it } from 'vitest';

import { parseTurnParam, stepSequence } from './selection';

describe('parseTurnParam', () => {
  it('reads a positive whole number', () => {
    expect(parseTurnParam('12')).toBe(12);
    expect(parseTurnParam('1')).toBe(1);
  });

  it('rejects everything else', () => {
    for (const bad of [null, undefined, '', '0', '-3', '3.5', 'abc', '1e3', ' 4', '4 ', '٣']) {
      expect(parseTurnParam(bad)).toBeNull();
    }
    expect(parseTurnParam('9'.repeat(30))).toBeNull();
  });
});

describe('stepSequence', () => {
  const turns = [1, 2, 3, 5, 8];

  it('moves one turn in either direction', () => {
    expect(stepSequence(turns, 3, 1)).toBe(5);
    expect(stepSequence(turns, 3, -1)).toBe(2);
  });

  it('picks the first turn going forward from nothing, the last going back', () => {
    expect(stepSequence(turns, null, 1)).toBe(1);
    expect(stepSequence(turns, null, -1)).toBe(8);
  });

  it('stays at the ends rather than wrapping', () => {
    expect(stepSequence(turns, 8, 1)).toBe(8);
    expect(stepSequence(turns, 1, -1)).toBe(1);
  });

  it('moves from a turn that is not loaded to the nearest one in that direction', () => {
    expect(stepSequence(turns, 4, 1)).toBe(5);
    expect(stepSequence(turns, 4, -1)).toBe(3);
    expect(stepSequence(turns, 99, 1)).toBe(99);
  });

  it('does nothing with no turns', () => {
    expect(stepSequence([], null, 1)).toBeNull();
    expect(stepSequence([], 4, -1)).toBe(4);
  });
});
