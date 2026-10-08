import { z } from 'zod';

import { fromLocalInputValue, isValidLocalInputValue, toLocalInputValue } from '@/lib/datetime';
import type {
  ConversationSession,
  ConversationSessionCreate,
  ConversationSessionSort,
  ConversationSessionUpdate,
  SessionChannel,
  SessionStatus,
} from '@/types/api';
import type { SortState } from '@/types/domain';

/**
 * Client-side validation and vocabulary for conversation sessions.
 *
 * Mirrors `apps/api/app/schemas/conversation_session.py`. Every name here
 * carries the conversation sense of "session"; the authentication sense lives in
 * `features/auth` and the two must never be confused, which is why the API's own
 * schemas carry the `Conversation` prefix.
 */

export const MAX_SESSION_TITLE_LENGTH = 200;
export const MAX_SESSION_NOTES_LENGTH = 4000;

export const SESSION_CHANNELS: readonly SessionChannel[] = ['CHAT', 'TRANSCRIPT', 'IMPORT'];

export const SESSION_CHANNEL_LABELS: Record<SessionChannel, string> = {
  CHAT: 'Chat',
  TRANSCRIPT: 'Transcript',
  IMPORT: 'Import',
};

/** Shown under each option, because the three are not self-explanatory. */
export const SESSION_CHANNEL_HINTS: Record<SessionChannel, string> = {
  CHAT: 'Typed into the composer, one message at a time',
  TRANSCRIPT: 'Pasted in as a whole conversation',
  IMPORT: 'Uploaded from a CSV or JSON file',
};

export const SESSION_STATUSES: readonly SessionStatus[] = ['DRAFT', 'ACTIVE', 'CLOSED'];

export const SESSION_STATUS_LABELS: Record<SessionStatus, string> = {
  DRAFT: 'Draft',
  ACTIVE: 'Active',
  CLOSED: 'Closed',
};

export const SESSION_STATUS_HINTS: Record<SessionStatus, string> = {
  DRAFT: 'Being assembled; not yet the conversation as it happened',
  ACTIVE: 'Open for new messages',
  CLOSED: 'Finished and safe to report on. Refuses new messages until reopened',
};

export const sessionFormSchema = z
  .object({
    title: z
      .string()
      .trim()
      .min(1, 'Give this conversation a title.')
      .max(
        MAX_SESSION_TITLE_LENGTH,
        `Keep the title under ${MAX_SESSION_TITLE_LENGTH} characters.`,
      ),
    notes: z.string().trim().max(MAX_SESSION_NOTES_LENGTH, 'Those notes are too long.').default(''),
    channel: z.enum(['CHAT', 'TRANSCRIPT', 'IMPORT']).default('CHAT'),
    status: z.enum(['DRAFT', 'ACTIVE', 'CLOSED']).default('DRAFT'),
    startedAt: z
      .string()
      .refine(isValidLocalInputValue, 'That is not a valid date and time.')
      .default(''),
    endedAt: z
      .string()
      .refine(isValidLocalInputValue, 'That is not a valid date and time.')
      .default(''),
  })
  .superRefine((values, ctx) => {
    if (values.startedAt === '' || values.endedAt === '') return;
    if (new Date(values.endedAt) < new Date(values.startedAt)) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        message: 'A conversation cannot end before it started.',
        path: ['endedAt'],
      });
    }
  });

export type SessionFormValues = z.infer<typeof sessionFormSchema>;

export const emptySessionForm: SessionFormValues = {
  title: '',
  notes: '',
  channel: 'CHAT',
  status: 'DRAFT',
  startedAt: '',
  endedAt: '',
};

export function toConversationSessionCreate(
  personId: string,
  values: SessionFormValues,
): ConversationSessionCreate {
  return {
    person_id: personId,
    title: values.title,
    notes: values.notes === '' ? null : values.notes,
    channel: values.channel,
    status: values.status,
    // Omitted rather than sent as null when blank: the API defaults it to now,
    // and an imported conversation from March must carry March's timestamp.
    started_at: fromLocalInputValue(values.startedAt),
    ended_at: fromLocalInputValue(values.endedAt),
  };
}

/**
 * The update payload, and the one place the closing rule has to be respected.
 *
 * `SessionService.update` stamps `ended_at` when a session is closed — but only
 * when `ended_at` is *absent from the request*. It applies
 * `model_dump(exclude_unset=True)`, so a payload that always sent
 * `ended_at: null` would close a conversation with no end time, and every
 * duration-based metric in M6 would then have to invent one.
 *
 * So the end is sent only when it means something:
 *
 * * the user entered one — send it;
 * * the user cleared one that existed, and is not closing — send `null`, which
 *   is a deliberate correction of a wrong end;
 * * otherwise — omit it, and let the service stamp the close itself.
 */
export function toConversationSessionUpdate(
  values: SessionFormValues,
  current: ConversationSession,
): ConversationSessionUpdate {
  const payload: ConversationSessionUpdate = {
    title: values.title,
    notes: values.notes === '' ? null : values.notes,
    channel: values.channel,
    status: values.status,
    started_at: fromLocalInputValue(values.startedAt) ?? current.started_at,
  };

  const endedAt = fromLocalInputValue(values.endedAt);
  if (endedAt !== null) {
    payload.ended_at = endedAt;
  } else if (current.ended_at !== null && values.status !== 'CLOSED') {
    payload.ended_at = null;
  }

  return payload;
}

export function fromConversationSession(session: ConversationSession): SessionFormValues {
  return {
    title: session.title,
    notes: session.notes ?? '',
    channel: session.channel,
    status: session.status,
    startedAt: toLocalInputValue(session.started_at),
    endedAt: toLocalInputValue(session.ended_at),
  };
}

// ------------------------------------------------------------- list state --

export const SESSION_SORT_FIELDS: readonly ConversationSessionSort[] = [
  'started_at',
  'created_at',
  'title',
  'message_count',
];

/** The conversation's own clock, newest first — not the row's creation time. */
export const DEFAULT_SESSION_SORT: SortState<ConversationSessionSort> = {
  field: 'started_at',
  direction: 'desc',
};

export function toSessionSort(sort: SortState | null): SortState<ConversationSessionSort> {
  if (!sort) return DEFAULT_SESSION_SORT;
  const field = SESSION_SORT_FIELDS.find((candidate) => candidate === sort.field);
  return field ? { field, direction: sort.direction } : DEFAULT_SESSION_SORT;
}

export const SESSION_STATUS_PARAM = 'status';

/**
 * The status filter's "no filter" option.
 *
 * Radix reserves the empty string for "nothing selected", so the unfiltered
 * choice needs a value of its own — otherwise the control renders its
 * placeholder and the user cannot tell an unfiltered list from an unanswered
 * control. Never sent to the API: it maps back to an absent query parameter.
 */
export const ALL_STATUSES = '__all__';

/** Narrow a status read out of the URL; anything else means "no filter". */
export function toSessionStatusFilter(value: string | null): SessionStatus | null {
  return SESSION_STATUSES.find((status) => status === value) ?? null;
}
