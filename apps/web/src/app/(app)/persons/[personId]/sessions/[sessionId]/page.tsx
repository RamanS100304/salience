import type { Metadata } from 'next';
import Link from 'next/link';
import { notFound } from 'next/navigation';

import { PageHeader } from '@/components/shared/page-header';
import { Badge } from '@/components/ui/badge';
import { requirePermission } from '@/features/auth/queries';
import { Transcript } from '@/features/messages/components/transcript';
import { getTranscriptFirstSlice } from '@/features/messages/queries';
import { getPerson } from '@/features/persons/queries';
import { SessionFacts } from '@/features/sessions/components/session-facts';
import { SessionLifecycleButton } from '@/features/sessions/components/session-lifecycle-button';
import { SessionRowActions } from '@/features/sessions/components/session-row-actions';
import { SessionStatusBadge } from '@/features/sessions/components/session-status-badge';
import { getConversationSession } from '@/features/sessions/queries';
import { ApiError } from '@/lib/api/problem';

interface SessionPageProps {
  params: Promise<{ personId: string; sessionId: string }>;
}

export async function generateMetadata({ params }: SessionPageProps): Promise<Metadata> {
  const { sessionId } = await params;
  try {
    const session = await getConversationSession(sessionId);
    return { title: session.title };
  } catch {
    return { title: 'Conversation' };
  }
}

/**
 * One conversation, and its transcript.
 *
 * Three server fetches, run in parallel because none of them depends on
 * another's result: the conversation, its subject, and the first slice of the
 * transcript. Awaiting them in sequence would make the page as slow as the sum
 * of three round trips for no reason.
 *
 * The `personId` in the URL is verified against the conversation rather than
 * trusted. A conversation reachable at another subject's path would make the
 * breadcrumb, the back link and every "delete and return here" action point at
 * the wrong subject — and would let a URL assert a relationship the database
 * does not have.
 */
export default async function SessionPage({ params }: SessionPageProps) {
  const user = await requirePermission('person:read_own');
  const { personId, sessionId } = await params;

  let session;
  try {
    session = await getConversationSession(sessionId);
  } catch (error) {
    if (error instanceof ApiError && (error.isNotFound || error.isForbidden)) notFound();
    throw error;
  }

  if (session.person_id !== personId) notFound();

  const [person, transcript] = await Promise.all([
    getPerson(personId),
    getTranscriptFirstSlice(sessionId),
  ]);

  const canWrite = user.permissions.includes('message:write');

  return (
    <div className="space-y-8">
      <PageHeader
        title={session.title}
        description={session.notes ?? undefined}
        eyebrow={
          <>
            <Link
              href={`/persons/${person.id}`}
              className="text-muted-foreground hover:text-foreground focus-visible:ring-ring/40 rounded text-sm transition-colors focus-visible:outline-none focus-visible:ring-2"
            >
              {person.code}
            </Link>
            <SessionStatusBadge status={session.status} />
            {session.status === 'CLOSED' ? <Badge variant="outline">Metrics final</Badge> : null}
          </>
        }
        actions={
          canWrite ? (
            <>
              <SessionLifecycleButton personId={person.id} session={session} />
              <SessionRowActions personId={person.id} session={session} afterDelete="navigate" />
            </>
          ) : undefined
        }
      />

      <SessionFacts session={session} />

      <Transcript
        session={session}
        initialPage={transcript}
        canWrite={canWrite}
        closedAction={
          canWrite ? (
            <SessionLifecycleButton personId={person.id} session={session} size="sm" />
          ) : null
        }
      />
    </div>
  );
}
