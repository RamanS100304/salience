import { BarChart3 } from 'lucide-react';
import type { Metadata } from 'next';
import Link from 'next/link';
import { notFound } from 'next/navigation';

import { PageHeader } from '@/components/shared/page-header';
import { CrumbNames } from '@/components/layout/crumb-names';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { DEFAULT_HIGH_RISK_THRESHOLD } from '@/features/analysis/certainty';
import { AnalysisWorkspace } from '@/features/analysis/components/analysis-workspace';
import { TurnFooter, TurnMeta } from '@/features/analysis/components/turn-signals';
import { getDisclaimerText } from '@/features/analysis/queries';
import { requirePermission } from '@/features/auth/queries';
import { ReportButton } from '@/features/reports/components/report-button';
import { Transcript } from '@/features/messages/components/transcript';
import { getTranscriptFirstSlice } from '@/features/messages/queries';
import { getPerson } from '@/features/persons/queries';
import { SessionFacts } from '@/features/sessions/components/session-facts';
import { SessionLifecycleButton } from '@/features/sessions/components/session-lifecycle-button';
import { SessionRowActions } from '@/features/sessions/components/session-row-actions';
import { SessionStatusBadge } from '@/features/sessions/components/session-status-badge';
import { getConversationSession } from '@/features/sessions/queries';
import { eager } from '@/lib/api/eager';
import { ApiError } from '@/lib/api/problem';
import { readReaderTimeZone } from '@/lib/reader-time-zone';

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
 * One conversation: its transcript, and the analysis workspace around it.
 *
 * Five server fetches, all started together because none of them depends on
 * another's result: the signed-in user, the conversation, its subject, the first
 * slice of the transcript, and the decision-support wording. Awaited in
 * sequence — which is how this page was first written — it cost four remote round
 * trips, and on a managed database (ADR-014) that is the difference between a page
 * and a wait.
 *
 * The page is where the two features meet (frontend invariant 11). The
 * workspace wraps the transcript without importing it, and the transcript is told
 * what to hang on each row — `TurnMeta` and `TurnFooter` are handed over as
 * component references, not imported by `features/messages`.
 *
 * The one thing that cannot be parallelised away is the check below. The
 * `personId` in the URL is verified against the conversation rather than
 * trusted: a conversation reachable at another subject's path would make the
 * breadcrumb, the back link and every "delete and return here" action point at
 * the wrong subject, and would let a URL assert a relationship the database does
 * not have. Starting the transcript before that check is settled costs one
 * discarded request on a URL nobody types by accident, and the API authorizes
 * every one of these calls independently in any case.
 */
export default async function SessionPage({ params }: SessionPageProps) {
  const { personId, sessionId } = await params;

  const pendingSession = eager(getConversationSession(sessionId));
  const pendingPerson = eager(getPerson(personId));
  const pendingTranscript = eager(getTranscriptFirstSlice(sessionId));
  // Never throws: a failed fetch leaves the notice on its built-in wording.
  const disclaimer = getDisclaimerText();

  const user = await requirePermission('person:read_own');

  let session;
  let person;
  let transcript;
  try {
    session = await pendingSession();
    person = await pendingPerson();
    transcript = await pendingTranscript();
  } catch (error) {
    if (error instanceof ApiError && (error.isNotFound || error.isForbidden)) notFound();
    throw error;
  }

  if (session.person_id !== personId) notFound();

  const canWrite = user.permissions.includes('message:write');
  const viewer = {
    id: user.id,
    fullName: user.full_name,
    role: user.role,
    permissions: user.permissions,
  };

  // From `lg` the page fills the window exactly (100dvh less the 3.5rem top bar
  // and the shell's 2rem of padding above and below), so the window never
  // scrolls: the transcript and the inspector each scroll in their own column.
  // Below `lg` the inspector is a sheet and the page scrolls as one.
  return (
    <div className="space-y-6 lg:flex lg:h-[calc(100dvh-7.5rem)] lg:flex-col lg:gap-4 lg:space-y-0">
      <CrumbNames names={{ [person.id]: person.code, [session.id]: session.title }} />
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
            {session.status === 'CLOSED' ? <Badge variant="outline">Figures final</Badge> : null}
          </>
        }
        actions={
          <>
            {/* A link, not the charts: they live on their own route so the
                workspace never loads the chart library (M6). */}
            <Button asChild variant="outline">
              <Link href={`/persons/${person.id}/sessions/${session.id}/analytics`}>
                <BarChart3 aria-hidden />
                Analytics
              </Link>
            </Button>
            {/* Every role may report on what it can read (ADR-072). */}
            <ReportButton
              draft={{ scope: 'SESSION', session_id: session.id }}
              title={`Report on ${session.title}`}
              description={`${person.code}’s conversation, whole: every message with its rating in words, and every reviewer note.`}
            />
            {canWrite ? (
              <>
                <SessionLifecycleButton personId={person.id} session={session} />
                <SessionRowActions personId={person.id} session={session} afterDelete="navigate" />
              </>
            ) : null}
          </>
        }
      />

      <SessionFacts
        session={session}
        timeZone={await readReaderTimeZone(user)}
        className="lg:shrink-0"
      />

      <AnalysisWorkspace
        session={session}
        initialPage={transcript}
        viewer={viewer}
        disclaimer={await disclaimer}
        riskThreshold={user.settings?.high_risk_threshold ?? DEFAULT_HIGH_RISK_THRESHOLD}
      >
        <Transcript
          session={session}
          initialPage={transcript}
          canWrite={canWrite}
          turnSlots={{ meta: TurnMeta, footer: TurnFooter }}
          closedAction={
            canWrite ? (
              <SessionLifecycleButton personId={person.id} session={session} size="sm" />
            ) : null
          }
        />
      </AnalysisWorkspace>
    </div>
  );
}
