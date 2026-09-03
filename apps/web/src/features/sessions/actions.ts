'use server';

import { revalidatePath } from 'next/cache';

import { endpoints } from '@/lib/api/endpoints';
import { serverFetch } from '@/lib/api/server';
import { type ActionOutcome, type ActionResult, toActionFailure } from '@/lib/forms/action-result';
import type { ConversationSession, SessionStatus } from '@/types/api';

import {
  type SessionFormValues,
  sessionFormSchema,
  toConversationSessionCreate,
  toConversationSessionUpdate,
} from './schemas';

/**
 * Conversation mutations.
 *
 * Every one of them revalidates two paths: the subject's page, which lists the
 * conversations, and the conversation's own page, which shows its header and
 * gates the composer on its status. Revalidating only the page the user is on
 * is the classic way a list goes stale behind a detail view.
 */

function parse(values: SessionFormValues) {
  const parsed = sessionFormSchema.safeParse(values);
  if (parsed.success) return { ok: true as const, values: parsed.data };

  const fieldErrors: Record<string, string> = {};
  for (const issue of parsed.error.issues) {
    const field = String(issue.path[0] ?? '');
    if (field && !fieldErrors[field]) fieldErrors[field] = issue.message;
  }
  return {
    ok: false as const,
    failure: {
      ok: false as const,
      message: 'Check the highlighted fields.',
      fieldErrors,
      code: 'VALIDATION_ERROR',
    },
  };
}

function revalidateSession(personId: string, sessionId?: string): void {
  revalidatePath('/persons');
  revalidatePath(`/persons/${personId}`);
  if (sessionId) revalidatePath(`/persons/${personId}/sessions/${sessionId}`);
}

export async function createSessionAction(
  personId: string,
  values: SessionFormValues,
): Promise<ActionResult<ConversationSession>> {
  const parsed = parse(values);
  if (!parsed.ok) return parsed.failure;

  try {
    const session = await serverFetch<ConversationSession>(
      endpoints.conversationSessions.create(),
      { method: 'POST', json: toConversationSessionCreate(personId, parsed.values) },
    );
    revalidateSession(personId, session.id);
    return { ok: true, data: session };
  } catch (error) {
    return toActionFailure(error, 'The conversation could not be created.');
  }
}

export async function updateSessionAction(
  personId: string,
  current: ConversationSession,
  values: SessionFormValues,
): Promise<ActionResult<ConversationSession>> {
  const parsed = parse(values);
  if (!parsed.ok) return parsed.failure;

  try {
    const session = await serverFetch<ConversationSession>(
      endpoints.conversationSessions.detail(current.id),
      { method: 'PATCH', json: toConversationSessionUpdate(parsed.values, current) },
    );
    revalidateSession(personId, session.id);
    return { ok: true, data: session };
  } catch (error) {
    return toActionFailure(error, 'The conversation could not be updated.');
  }
}

/**
 * Close or reopen, as its own action rather than through the edit form.
 *
 * It sends `status` and nothing else, and that is the point. The service stamps
 * `ended_at` when a session closes — but only when the request does not carry
 * one, because it applies `model_dump(exclude_unset=True)`. A "close" that went
 * through the full form would send the empty end field as `null`, suppress the
 * stamp, and leave a closed conversation with no duration for M6 to measure.
 */
export async function setSessionStatusAction(
  personId: string,
  sessionId: string,
  status: SessionStatus,
): Promise<ActionResult<ConversationSession>> {
  try {
    const session = await serverFetch<ConversationSession>(
      endpoints.conversationSessions.detail(sessionId),
      { method: 'PATCH', json: { status } },
    );
    revalidateSession(personId, sessionId);
    return { ok: true, data: session };
  } catch (error) {
    return toActionFailure(error, 'The conversation status could not be changed.');
  }
}

export async function deleteSessionAction(
  personId: string,
  sessionId: string,
): Promise<ActionOutcome> {
  try {
    await serverFetch<void>(endpoints.conversationSessions.detail(sessionId), {
      method: 'DELETE',
    });
    revalidateSession(personId, sessionId);
    return { ok: true, data: null };
  } catch (error) {
    return toActionFailure(error, 'The conversation could not be deleted.');
  }
}
