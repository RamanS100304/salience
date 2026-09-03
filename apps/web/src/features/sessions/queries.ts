import 'server-only';

import { cache } from 'react';

import { endpoints } from '@/lib/api/endpoints';
import { serverFetch } from '@/lib/api/server';
import type {
  ConversationSession,
  ConversationSessionPage,
  ConversationSessionSort,
  SessionStatus,
} from '@/types/api';
import type { SortState } from '@/types/domain';

/**
 * Server-side reads for conversations.
 *
 * The list is always scoped to a subject — `/persons/{id}/sessions` rather than
 * the flat `/sessions` collection. The route tree says the same thing
 * (§3.3): a conversation is only ever read in the context of whose it is, and a
 * global list of conversations belonging to nobody in particular is a screen
 * with no question behind it. The flat endpoint stays available for M8's global
 * search, which is where a cross-subject view earns its place.
 */

export interface SessionListParams {
  page: number;
  pageSize: number;
  sort: SortState<ConversationSessionSort>;
  status: SessionStatus | null;
}

export async function listPersonSessions(
  personId: string,
  params: SessionListParams,
): Promise<ConversationSessionPage> {
  const query = new URLSearchParams({
    page: String(params.page),
    page_size: String(params.pageSize),
    sort: params.sort.field,
    direction: params.sort.direction,
  });
  if (params.status) query.set('status', params.status);

  return serverFetch<ConversationSessionPage>(
    `${endpoints.persons.sessions(personId)}?${query.toString()}`,
  );
}

/** One conversation. Request-cached, as the page and its header both need it. */
export const getConversationSession = cache(
  async (sessionId: string): Promise<ConversationSession> => {
    return serverFetch<ConversationSession>(endpoints.conversationSessions.detail(sessionId));
  },
);
