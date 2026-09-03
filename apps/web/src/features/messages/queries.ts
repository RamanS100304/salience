import 'server-only';

import { endpoints } from '@/lib/api/endpoints';
import { serverFetch } from '@/lib/api/server';
import type { TranscriptPage } from '@/types/api';

import { TRANSCRIPT_PAGE_SIZE } from './api';

/**
 * The first slice of a transcript, fetched on the server.
 *
 * Handed to the client transcript as React Query's `initialData`, which is what
 * removes the loading spinner from the first paint: the page arrives with its
 * turns already in it, and the client cache starts warm rather than empty
 * (§8.1). Only the first slice — everything after it is a scroll the user has
 * not asked for yet.
 */
export async function getTranscriptFirstSlice(sessionId: string): Promise<TranscriptPage> {
  return serverFetch<TranscriptPage>(
    `${endpoints.conversationSessions.transcript(sessionId)}?limit=${TRANSCRIPT_PAGE_SIZE}`,
  );
}
