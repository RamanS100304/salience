import type { ExplanationToken } from '@/types/api';

/**
 * Placing explanation tokens in the text they explain.
 *
 * The API returns the explanation as a list of words, not as character offsets,
 * so something has to find where each word sits in the message. That something
 * must agree with the server exactly: the pipeline refuses to store a result
 * whose tokens do not all occur "in reading order" (`_validate_explanation` in
 * `apps/api/app/ai/pipeline.py`, using `apps/api/app/ai/placement.py`, which the
 * PDF report shares since M7), and the guarantee it gives is only worth
 * anything if this file uses the same rule to read it back.
 *
 * ## The rule
 *
 * Keep a cursor, starting at 0. For each token, in the order given, search for
 * the token's word as a whole word, case-insensitively, from the cursor onwards,
 * then move the cursor to the end of that match. A word that repeats in the
 * message is therefore attributed to the occurrence its token was actually
 * listed against — the second "tired" belongs to the second "tired" token — and
 * it is not a global find-and-replace, which would light up every occurrence
 * with the weight of one.
 *
 * "Whole word" means not embedded in a longer run of letters, digits or
 * underscores. It is written with lookarounds rather than `\b` because a token
 * such as `self-harm` or `can't` contains non-word characters, and `\b` would
 * put a boundary inside it. The server's `\w` is Unicode-aware, so the class
 * here is `[\p{L}\p{N}_]` with the `u` flag; `src/features/analysis/highlight.test.ts`
 * checks that against positions the Python implementation produced.
 *
 * ## Tokens that cannot be placed
 *
 * The server guarantees every token of a *fresh* result can be placed. A token
 * can still fail to place here when the message was edited after it was
 * analysed (the stored result describes the old text), or when a future
 * provider is looser than this one. Those tokens are reported, not thrown away
 * silently and not forced onto some other occurrence: the caller shows that the
 * explanation no longer lines up with the text. The scan carries on with the
 * next token from the same cursor, so one miss does not cost the rest.
 */

/** One run of the message: plain text, or a word an explanation token covers. */
export type HighlightSegment =
  | { readonly kind: 'plain'; readonly text: string }
  | {
      readonly kind: 'token';
      readonly text: string;
      /** Position of the token in the explanation list — the key everything else shares. */
      readonly tokenIndex: number;
      readonly token: ExplanationToken;
    };

export interface HighlightResult {
  /** Concatenating every segment's text reproduces the message exactly. */
  readonly segments: readonly HighlightSegment[];
  /** `tokenIndex` of every token that was placed, in reading order. */
  readonly placed: readonly number[];
  /** Tokens that no occurrence could be found for, in the order given. */
  readonly unplaced: readonly { readonly tokenIndex: number; readonly token: ExplanationToken }[];
}

const REGEX_SPECIALS = /[.*+?^${}()|[\]\\]/;

/** Characters that count as part of a word — the Unicode reading of Python's `\w`. */
const WORD_CHAR = String.raw`[\p{L}\p{N}_]`;

/**
 * The four letters Python's case-insensitive matching treats as one.
 *
 * `re.IGNORECASE` folds `İ` (dotted capital) and `ı` (dotless small) onto `i`,
 * through its simple lower-casing and its equivalence table. JavaScript's `iu`
 * flags follow Unicode case *folding*, which keeps them apart, so a message that
 * says `İstanbul` would place a token `istanbul` on the server and not here. The
 * parity test caught exactly that; widening these four letters closes it. Every
 * other equivalence Python applies (`ſ`/`s`, the Kelvin sign, `µ`/`μ`, …) is
 * already folded by `iu`.
 */
const DOTTED_I_FAMILY = new Set(['i', 'I', '\u0130', '\u0131']);
const DOTTED_I_CLASS = '[iI\\u0130\\u0131]';

/** One character of a word as pattern source. */
function patternFor(char: string): string {
  if (DOTTED_I_FAMILY.has(char)) return DOTTED_I_CLASS;
  return REGEX_SPECIALS.test(char) ? `\\${char}` : char;
}

/** A global pattern, so `lastIndex` can carry the cursor. */
function wholeWord(word: string): RegExp {
  // `Array.from` walks code points, so an astral character is not split in two.
  const body = Array.from(word, patternFor).join('');
  return new RegExp(`(?<!${WORD_CHAR})${body}(?!${WORD_CHAR})`, 'giu');
}

/**
 * Locate each token in `text` using the scan described above.
 *
 * Pure and total: any text and any token list produce a result, and a token with
 * an empty word (which the API never sends) is simply unplaced.
 */
export function placeTokens(text: string, tokens: readonly ExplanationToken[]): HighlightResult {
  const segments: HighlightSegment[] = [];
  const placed: number[] = [];
  const unplaced: { tokenIndex: number; token: ExplanationToken }[] = [];

  let cursor = 0;
  let emitted = 0;

  tokens.forEach((token, tokenIndex) => {
    if (token.word.length === 0) {
      unplaced.push({ tokenIndex, token });
      return;
    }

    const pattern = wholeWord(token.word);
    pattern.lastIndex = cursor;
    const match = pattern.exec(text);

    if (!match) {
      unplaced.push({ tokenIndex, token });
      return;
    }

    const start = match.index;
    const end = start + match[0].length;

    if (start > emitted) {
      segments.push({ kind: 'plain', text: text.slice(emitted, start) });
    }
    segments.push({ kind: 'token', text: match[0], tokenIndex, token });
    placed.push(tokenIndex);

    emitted = end;
    cursor = end;
  });

  if (emitted < text.length) {
    segments.push({ kind: 'plain', text: text.slice(emitted) });
  }

  return { segments, placed, unplaced };
}

/**
 * How strongly to draw a token, from 0 to 1, from `|weight|`.
 *
 * The weight is already in `[-1, 1]`. It is clamped rather than trusted, and the
 * result is floored at a visible minimum: a token the model listed at all
 * deserves to be seen, and 0.02 of an alpha channel is invisible on a dark
 * surface. The ceiling stays below 1 so a highlighted word never becomes a solid
 * block that hides its own letters.
 */
export function highlightStrength(weight: number): number {
  const magnitude = Math.min(1, Math.abs(Number.isFinite(weight) ? weight : 0));
  return 0.12 + magnitude * 0.5;
}

/**
 * A coarse label for a weight, for the screen reader and the tooltip.
 *
 * Colour and opacity carry strength visually; this carries it as words, so the
 * same information is available without perceiving either (§8.2).
 */
export function weightLabel(weight: number): 'strong' | 'moderate' | 'slight' {
  const magnitude = Math.abs(weight);
  if (magnitude >= 0.6) return 'strong';
  if (magnitude >= 0.3) return 'moderate';
  return 'slight';
}

/** Signed to two decimals, always with an explicit sign: `+0.85`, `−0.40`. */
export function formatWeight(weight: number): string {
  const rounded = Math.round(weight * 100) / 100;
  const sign = rounded > 0 ? '+' : rounded < 0 ? '−' : '';
  return `${sign}${Math.abs(rounded).toFixed(2)}`;
}

function ordinal(n: number): string {
  const tens = n % 100;
  if (tens >= 11 && tens <= 13) return `${n}th`;
  switch (n % 10) {
    case 1:
      return `${n}st`;
    case 2:
      return `${n}nd`;
    case 3:
      return `${n}rd`;
    default:
      return `${n}th`;
  }
}

/**
 * Tell repeated words apart in a list of tokens.
 *
 * `tired` can be listed twice with different weights, and a list that shows two
 * rows both labelled "tired" leaves the reader to guess which is which. The
 * label is the token's position among those sharing its word, in the order the
 * explainer listed them — which is also the order the highlighter placed them
 * in, so "2nd" in the list is the second highlighted occurrence in the text.
 *
 * `null` for a word that appears once, where a label would be noise.
 */
export function occurrenceLabels(tokens: readonly ExplanationToken[]): (string | null)[] {
  const totals = new Map<string, number>();
  for (const token of tokens) {
    const key = token.word.toLocaleLowerCase();
    totals.set(key, (totals.get(key) ?? 0) + 1);
  }

  const seen = new Map<string, number>();
  return tokens.map((token) => {
    const key = token.word.toLocaleLowerCase();
    if ((totals.get(key) ?? 0) < 2) return null;
    const next = (seen.get(key) ?? 0) + 1;
    seen.set(key, next);
    return ordinal(next);
  });
}
