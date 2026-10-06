/**
 * Which turn is selected, as the URL says it, and how to move the selection.
 *
 * The selection lives in `?turn=<sequence_no>` so a link to an analysis opens on
 * that analysis and the back button is not hijacked (it is written with
 * `replaceState`, not pushed). The sequence number is the transcript's stable
 * identity — a report in October refers to "turn 12" — so it is also the right
 * thing to put in a link.
 */

/** A positive whole number, or `null` for anything else (absent, `0`, `3.5`, `abc`). */
export function parseTurnParam(value: string | null | undefined): number | null {
  if (!value || !/^\d+$/.test(value)) return null;
  const parsed = Number(value);
  return Number.isSafeInteger(parsed) && parsed >= 1 ? parsed : null;
}

/**
 * The sequence number one step from `current`, among the turns loaded.
 *
 * With nothing selected, forward picks the first turn and backward the last.
 * Past either end it stays where it is rather than wrapping: wrapping from the
 * last loaded turn to the first would look like a jump, and "the last loaded"
 * is not the end of a conversation that has more pages.
 */
export function stepSequence(
  sequences: readonly number[],
  current: number | null,
  direction: 1 | -1,
): number | null {
  if (sequences.length === 0) return current;
  if (current === null) {
    return direction === 1 ? (sequences[0] ?? null) : (sequences.at(-1) ?? null);
  }

  const position = sequences.indexOf(current);
  if (position === -1) {
    // The selected turn is not loaded (or was deleted): take the nearest one in
    // the direction of travel, so a key press always moves somewhere sensible.
    const candidates =
      direction === 1 ? sequences.filter((n) => n > current) : sequences.filter((n) => n < current);
    return (direction === 1 ? candidates[0] : candidates.at(-1)) ?? current;
  }

  return sequences[position + direction] ?? current;
}
