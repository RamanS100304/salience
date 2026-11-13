import { describe, expect, it } from 'vitest';

import { catchSentence, formatScore, formatShare, riskRanges } from './format';

describe('formatScore', () => {
  it('always shows two places, so a list of lines reads evenly', () => {
    expect(formatScore(0.2)).toBe('0.20');
    expect(formatScore(0.95)).toBe('0.95');
    expect(formatScore(0.18)).toBe('0.18');
  });
});

describe('formatShare', () => {
  it('writes a share as a natural frequency, never a percentage', () => {
    expect(formatShare(0.9)).toBe('9 in 10');
    expect(formatShare(0.97)).toBe('97 in 100');
    expect(formatShare(0.5)).toBe('5 in 10');
  });

  it('says "about" when the share does not fall on a hundredth', () => {
    expect(formatShare(0.905)).toBe('about 91 in 100');
    expect(formatShare(0.123)).toBe('about 12 in 100');
  });

  it('survives floating-point shares such as 0.07 * 10', () => {
    expect(formatShare(0.7)).toBe('7 in 10');
    expect(formatShare(0.29)).toBe('29 in 100');
  });

  it('says "all" for the whole', () => {
    expect(formatShare(1)).toBe('all');
  });
});

describe('riskRanges', () => {
  const bands = [
    { level: 'High', cutoff: 0.95, catches: 0.9 },
    { level: 'Medium', cutoff: 0.18, catches: 0.97 },
  ] as const;

  it('turns the two lines into three ratings, highest first', () => {
    expect(riskRanges(bands).map(({ level, from, to, words }) => [level, from, to, words])).toEqual(
      [
        ['High', 0.95, 1, '0.95 or more'],
        ['Medium', 0.18, 0.95, '0.18 up to 0.95'],
        ['Low', 0, 0.18, 'below 0.18'],
      ],
    );
  });

  it('carries what each line caught, and nothing for Low', () => {
    expect(riskRanges(bands).map((range) => range.catches)).toEqual([0.9, 0.97, null]);
  });

  it('carries null when the notes are not current', () => {
    const withheld = bands.map((band) => ({ ...band, catches: null }));
    expect(riskRanges(withheld).map((range) => range.catches)).toEqual([null, null, null]);
  });

  it('follows whatever lines the card holds', () => {
    const retuned = [
      { level: 'High', cutoff: 0.8 },
      { level: 'Medium', cutoff: 0.3 },
    ] as const;
    expect(riskRanges(retuned).map((range) => range.words)).toEqual([
      '0.80 or more',
      '0.30 up to 0.80',
      'below 0.30',
    ]);
  });
});

describe('catchSentence', () => {
  const [high, medium, low] = riskRanges([
    { level: 'High', cutoff: 0.95, catches: 0.9 },
    { level: 'Medium', cutoff: 0.18, catches: 0.97 },
  ]);

  it('says where High was measured, when the notes say so', () => {
    expect(catchSentence(high!, 'a set of posts kept aside from training')).toBe(
      'On a set of posts kept aside from training, this line caught 9 in 10 at-risk messages.',
    );
  });

  it('still reads without a place', () => {
    expect(catchSentence(high!, null)).toBe(
      'When this line was set, it caught 9 in 10 at-risk messages.',
    );
  });

  it('counts Medium together with High', () => {
    expect(catchSentence(medium!, 'anywhere')).toBe(
      'Together with High, this line caught 97 in 100 of them.',
    );
  });

  it('says nothing about a line when the notes are not current, and Low is below both', () => {
    const [h, m, l] = riskRanges([
      { level: 'High', cutoff: 0.95 },
      { level: 'Medium', cutoff: 0.18 },
    ]);
    expect([catchSentence(h!, null), catchSentence(m!, null), catchSentence(l!, null)]).toEqual([
      null,
      null,
      'Below both lines.',
    ]);
    expect(catchSentence(low!, 'x')).toBe('Below both lines.');
  });
});
