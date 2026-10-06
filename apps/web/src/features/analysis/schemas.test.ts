import { describe, expect, it } from 'vitest';

import { MAX_NOTE_LENGTH, MAX_TAG_NAME_LENGTH, noteFormSchema, tagNameProblem } from './schemas';

describe('noteFormSchema', () => {
  it('trims before measuring', () => {
    expect(noteFormSchema.parse({ body: '  hello  ' }).body).toBe('hello');
    expect(noteFormSchema.safeParse({ body: '   ' }).success).toBe(false);
  });

  it('allows exactly the limit and no more', () => {
    expect(noteFormSchema.safeParse({ body: 'x'.repeat(MAX_NOTE_LENGTH) }).success).toBe(true);
    expect(noteFormSchema.safeParse({ body: 'x'.repeat(MAX_NOTE_LENGTH + 1) }).success).toBe(false);
  });
});

describe('tagNameProblem', () => {
  it('accepts a normal name', () => {
    expect(tagNameProblem('follow-up')).toBeNull();
  });

  it('rejects empty and over-long names with a sentence', () => {
    expect(tagNameProblem('   ')).toMatch(/name/i);
    expect(tagNameProblem('x'.repeat(MAX_TAG_NAME_LENGTH + 1))).toMatch(/under/);
  });
});
