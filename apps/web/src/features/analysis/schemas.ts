import { z } from 'zod';

/**
 * Validation for what the analysis workspace lets a person type.
 *
 * The bounds mirror the API (`MAX_NOTE_LENGTH` in `apps/api/app/models/reviewer_note.py`,
 * `MAX_TAG_NAME_LENGTH` in `models/tag.py`, `MAX_TAGS_PER_MESSAGE` in
 * `schemas/annotation.py`). The database `CHECK` constraints are the ones that
 * are actually true; these exist so a person is told before the round trip.
 */

export const MAX_NOTE_LENGTH = 4_000;
export const MAX_TAG_NAME_LENGTH = 40;
export const MAX_TAGS_PER_TURN = 20;

export const noteFormSchema = z.object({
  body: z
    .string()
    .trim()
    .min(1, 'Write something before saving.')
    .max(MAX_NOTE_LENGTH, `Keep a note under ${MAX_NOTE_LENGTH.toLocaleString()} characters.`),
});

export type NoteFormValues = z.infer<typeof noteFormSchema>;

export const tagNameSchema = z
  .string()
  .trim()
  .min(1, 'Give the tag a name.')
  .max(MAX_TAG_NAME_LENGTH, `Keep a tag name under ${MAX_TAG_NAME_LENGTH} characters.`);

/** `null` when the name is acceptable, otherwise the sentence to show. */
export function tagNameProblem(name: string): string | null {
  const result = tagNameSchema.safeParse(name);
  return result.success ? null : (result.error.issues[0]?.message ?? 'That name is not valid.');
}
