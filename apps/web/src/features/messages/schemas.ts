import { z } from 'zod';

import { isValidLocalInputValue } from '@/lib/datetime';
import type { Speaker } from '@/types/api';

/**
 * Message vocabulary and validation.
 *
 * Mirrors `apps/api/app/schemas/message.py`, including the 10,000-character
 * bound, which is enforced three times: here, in Pydantic, and by a `CHECK`
 * constraint on the column. The last of those is the one that is actually true.
 */

/** The same bound as `MAX_MESSAGE_LENGTH` in `apps/api/app/models/message.py`. */
export const MAX_MESSAGE_LENGTH = 10_000;

export const SPEAKERS: readonly Speaker[] = ['SUBJECT', 'COUNSELOR', 'SYSTEM'];

// Defined beside `SpeakerBadge` in `components/shared`, which the analysis
// inspector draws as well. Re-exported so this feature's own imports stay put.
export { SPEAKER_LABELS } from '@/components/shared/speaker-badge';

/**
 * Why the distinction is not cosmetic.
 *
 * Only `SUBJECT` turns are analysed for distress. Running a distress model over
 * a counsellor's words would attribute the counsellor's language to the person
 * being assessed — so mislabelling a speaker in an import is a data-quality
 * failure that reaches all the way to a prediction, not a display preference.
 */
export const SPEAKER_HINTS: Record<Speaker, string> = {
  SUBJECT: 'The person being supported. Only these turns are analysed for distress.',
  COUNSELOR: 'The practitioner. Recorded for context; never scored as the subject.',
  SYSTEM: 'A note, a prompt, or an automated event in the transcript.',
};

export const messageFormSchema = z.object({
  content: z
    .string()
    .trim()
    .min(1, 'Write something before sending.')
    .max(
      MAX_MESSAGE_LENGTH,
      `Keep a turn under ${MAX_MESSAGE_LENGTH.toLocaleString()} characters.`,
    ),
  speaker: z.enum(['SUBJECT', 'COUNSELOR', 'SYSTEM']).default('SUBJECT'),
  sentAt: z
    .string()
    .refine(isValidLocalInputValue, 'That is not a valid date and time.')
    .default(''),
});

export type MessageFormValues = z.infer<typeof messageFormSchema>;

export const emptyMessageForm: MessageFormValues = {
  content: '',
  speaker: 'SUBJECT',
  sentAt: '',
};
