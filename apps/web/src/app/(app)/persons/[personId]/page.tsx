import { BarChart3 } from 'lucide-react';
import type { Metadata } from 'next';
import Link from 'next/link';
import { notFound } from 'next/navigation';
import { Suspense } from 'react';

import { PageHeader } from '@/components/shared/page-header';
import { CrumbName } from '@/components/layout/crumb-names';
import { SkeletonTable } from '@/components/shared/skeletons';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { requirePermission } from '@/features/auth/queries';
import { PersonFacts } from '@/features/persons/components/person-facts';
import { PersonRowActions } from '@/features/persons/components/person-row-actions';
import { getPerson } from '@/features/persons/queries';
import { NewSessionButton } from '@/features/sessions/components/new-session-button';
import { SessionsTable } from '@/features/sessions/components/sessions-table';
import { listPersonSessions } from '@/features/sessions/queries';
import {
  DEFAULT_SESSION_SORT,
  SESSION_STATUS_PARAM,
  toSessionSort,
  toSessionStatusFilter,
} from '@/features/sessions/schemas';
import { eager } from '@/lib/api/eager';
import { ApiError } from '@/lib/api/problem';
import { readReaderTimeZone } from '@/lib/reader-time-zone';
import { toSearchParams } from '@/lib/table/search-params';
import { readTableState } from '@/lib/table/state';

interface PersonPageProps {
  params: Promise<{ personId: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}

/**
 * A 404 rather than a 403 for a subject the caller may not read is the API's
 * decision, not this page's (M3 §5.1): a 403 on a real id would confirm the id
 * is real, which turns the endpoint into an existence oracle over a pseudonymous
 * dataset. This page has nothing to distinguish, and calls `notFound()` for
 * both.
 */
export async function generateMetadata({ params }: PersonPageProps): Promise<Metadata> {
  const { personId } = await params;
  try {
    const person = await getPerson(personId);
    return { title: person.code };
  } catch {
    return { title: 'Person' };
  }
}

export default async function PersonPage({ params, searchParams }: PersonPageProps) {
  const { personId } = await params;
  const query = toSearchParams(await searchParams);
  const table = readTableState(query, { sort: DEFAULT_SESSION_SORT });

  // All three requests are started together. None of them depends on another's
  // result, and on a managed database each one is a remote round trip — awaited
  // in sequence this page cost three of them, which is most of the time a user
  // spends looking at a spinner. `eager` keeps that safe in front of the guard.
  const pendingPerson = eager(getPerson(personId));
  const pendingSessions = eager(
    listPersonSessions(personId, {
      page: table.page,
      pageSize: table.pageSize,
      sort: toSessionSort(table.sort),
      status: toSessionStatusFilter(query.get(SESSION_STATUS_PARAM)),
    }),
  );

  const user = await requirePermission('person:read_own');

  let person;
  let sessions;
  try {
    person = await pendingPerson();
    sessions = await pendingSessions();
  } catch (error) {
    if (error instanceof ApiError && (error.isNotFound || error.isForbidden)) notFound();
    throw error;
  }

  const canWrite = user.permissions.includes('person:write');

  return (
    <div className="space-y-8">
      <CrumbName id={person.id} label={person.code} />
      <PageHeader
        title={person.code}
        description={
          person.description ??
          'No description recorded. Add some context so this person is recognisable later.'
        }
        eyebrow={<Badge variant="outline">Person</Badge>}
        actions={
          <>
            {/* Every role may read a subject's figures (M6); only the writes are gated. */}
            <Button asChild variant="outline">
              <Link href={`/persons/${person.id}/analytics`}>
                <BarChart3 aria-hidden />
                Analytics
              </Link>
            </Button>
            {canWrite ? (
              <>
                <NewSessionButton personId={person.id} />
                <PersonRowActions person={person} afterDelete="navigate" />
              </>
            ) : null}
          </>
        }
      />

      <PersonFacts person={person} timeZone={await readReaderTimeZone(user)} />

      <section className="space-y-4" aria-label="Conversations">
        <h2 className="text-sm font-medium">Conversations</h2>
        <Suspense fallback={<SkeletonTable rows={5} columns={5} />}>
          <SessionsTable personId={person.id} page={sessions} canWrite={canWrite} />
        </Suspense>
      </section>
    </div>
  );
}
