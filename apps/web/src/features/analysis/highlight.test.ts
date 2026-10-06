import { describe, expect, it } from 'vitest';

import type { ExplanationToken } from '@/types/api';

import { PARITY_CASES } from './highlight.fixtures';
import {
  formatWeight,
  highlightStrength,
  occurrenceLabels,
  placeTokens,
  weightLabel,
} from './highlight';

const risk = (word: string, weight = 0.5): ExplanationToken => ({
  word,
  weight,
  type: 'risk_driver',
});

/** JavaScript indexes are UTF-16 code units; Python's are code points. */
function codePointIndex(text: string, utf16Index: number): number {
  return Array.from(text.slice(0, utf16Index)).length;
}

describe('placeTokens', () => {
  it('reproduces the message exactly from its segments', () => {
    const text = 'I feel trapped and exhausted, so tired.';
    const { segments } = placeTokens(text, [risk('trapped'), risk('exhausted'), risk('tired')]);
    expect(segments.map((segment) => segment.text).join('')).toBe(text);
  });

  it('attributes a repeated word to the occurrence its token was listed against', () => {
    const text = 'tired of being tired';
    const { segments, placed } = placeTokens(text, [risk('tired', 0.2), risk('tired', 0.9)]);
    const tokens = segments.filter((segment) => segment.kind === 'token');
    expect(placed).toEqual([0, 1]);
    expect(tokens.map((segment) => segment.text)).toEqual(['tired', 'tired']);
    expect(segments[0]).toMatchObject({ kind: 'token', tokenIndex: 0 });
    expect(segments.at(-1)).toMatchObject({ kind: 'token', tokenIndex: 1 });
  });

  it('does not light up occurrences that no token was listed against', () => {
    const { segments } = placeTokens('tired and tired and tired', [risk('tired')]);
    expect(segments.filter((segment) => segment.kind === 'token')).toHaveLength(1);
  });

  it('keeps the original casing of the text', () => {
    const { segments } = placeTokens('I am EXHAUSTED', [risk('exhausted')]);
    expect(segments.at(-1)).toMatchObject({ kind: 'token', text: 'EXHAUSTED' });
  });

  it('refuses to match inside a longer word', () => {
    const { placed, unplaced } = placeTokens('sunlight', [risk('sun')]);
    expect(placed).toEqual([]);
    expect(unplaced.map((entry) => entry.tokenIndex)).toEqual([0]);
  });

  it('treats an underscore and a digit as part of a word', () => {
    expect(placeTokens('under_score', [risk('score')]).placed).toEqual([]);
    expect(placeTokens('123abc', [risk('123')]).placed).toEqual([]);
  });

  it('places tokens that contain punctuation', () => {
    const { segments } = placeTokens("it's self-harm, can't", [risk('self-harm'), risk("can't")]);
    expect(segments.filter((segment) => segment.kind === 'token').map((s) => s.text)).toEqual([
      'self-harm',
      "can't",
    ]);
  });

  it('reports a token out of reading order as unplaced and carries on', () => {
    // "b" comes before "a" in the text, so after "b" there is no "a" to find.
    const { placed, unplaced } = placeTokens('a b c', [risk('b'), risk('a'), risk('c')]);
    expect(placed).toEqual([0, 2]);
    expect(unplaced.map((entry) => entry.tokenIndex)).toEqual([1]);
  });

  it('reports every token as unplaced when the text has changed under it', () => {
    const { segments, unplaced } = placeTokens('Completely different words.', [risk('trapped')]);
    expect(segments).toEqual([{ kind: 'plain', text: 'Completely different words.' }]);
    expect(unplaced).toHaveLength(1);
  });

  it('handles empty input and empty words without throwing', () => {
    expect(placeTokens('', []).segments).toEqual([]);
    expect(placeTokens('text', []).segments).toEqual([{ kind: 'plain', text: 'text' }]);
    expect(placeTokens('text', [risk('')]).unplaced).toHaveLength(1);
  });

  it('does not treat regular-expression characters in a word as syntax', () => {
    const { placed } = placeTokens('cost is $5.00 (maybe)', [risk('$5.00'), risk('(maybe)')]);
    expect(placed).toEqual([0, 1]);
  });

  it('keeps a stable key (the list position) for every placed token', () => {
    const { segments } = placeTokens('a b', [risk('a'), risk('b')]);
    const keys = segments.flatMap((segment) =>
      segment.kind === 'token' ? [segment.tokenIndex] : [],
    );
    expect(keys).toEqual([0, 1]);
  });
});

describe('agreement with the server', () => {
  // The cases the server's matcher produced (see the fixture's header). If this
  // fails, the interface would highlight different words from the ones the
  // pipeline validated, which is the failure the one-rule design exists to prevent.
  it.each(PARITY_CASES.map((fixture) => [fixture.text, fixture] as const))(
    'places the same words as the pipeline in %j',
    (_label, fixture) => {
      const tokens = fixture.words.map((word) => risk(word));
      const result = placeTokens(fixture.text, tokens);

      let offset = 0;
      const actual: ({ start: number; text: string } | null)[] = tokens.map((_, tokenIndex) => {
        const segmentIndex = result.segments.findIndex(
          (segment) => segment.kind === 'token' && segment.tokenIndex === tokenIndex,
        );
        if (segmentIndex === -1) return null;
        offset = result.segments
          .slice(0, segmentIndex)
          .reduce((sum, segment) => sum + segment.text.length, 0);
        return {
          start: codePointIndex(fixture.text, offset),
          text: result.segments[segmentIndex]?.text ?? '',
        };
      });

      expect(actual).toEqual(fixture.matches);
    },
  );
});

describe('highlightStrength', () => {
  it('grows with the magnitude and ignores the sign', () => {
    expect(highlightStrength(-0.8)).toBe(highlightStrength(0.8));
    expect(highlightStrength(0.9)).toBeGreaterThan(highlightStrength(0.2));
  });

  it('stays visible at the bottom and below solid at the top', () => {
    expect(highlightStrength(0)).toBeGreaterThan(0.1);
    expect(highlightStrength(1)).toBeLessThan(0.7);
  });

  it('clamps rather than trusts', () => {
    expect(highlightStrength(5)).toBe(highlightStrength(1));
    expect(highlightStrength(Number.NaN)).toBe(highlightStrength(0));
  });
});

describe('weightLabel and formatWeight', () => {
  it('buckets magnitude into words', () => {
    expect(weightLabel(0.85)).toBe('strong');
    expect(weightLabel(-0.4)).toBe('moderate');
    expect(weightLabel(0.1)).toBe('slight');
  });

  it('always signs a non-zero weight', () => {
    expect(formatWeight(0.85)).toBe('+0.85');
    expect(formatWeight(-0.4)).toBe('−0.40');
    expect(formatWeight(0)).toBe('0.00');
  });
});

describe('occurrenceLabels', () => {
  it('labels only words that repeat, in the order they were listed', () => {
    const labels = occurrenceLabels([risk('tired'), risk('alone'), risk('Tired'), risk('tired')]);
    expect(labels).toEqual(['1st', null, '2nd', '3rd']);
  });

  it('uses the right suffix for the teens and beyond', () => {
    const tokens = Array.from({ length: 13 }, () => risk('x'));
    const labels = occurrenceLabels(tokens);
    expect([labels[10], labels[11], labels[12]]).toEqual(['11th', '12th', '13th']);
    expect(labels[3]).toBe('4th');
  });

  it('is empty for no tokens', () => {
    expect(occurrenceLabels([])).toEqual([]);
  });
});
