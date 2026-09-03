import type { Metadata } from 'next';
import { Suspense } from 'react';

import { PageHeader } from '@/components/shared/page-header';
import { SkeletonTable } from '@/components/shared/skeletons';
import { requirePermission } from '@/features/auth/queries';
import { NewPersonButton } from '@/features/persons/components/new-person-button';
import { PersonsTable } from '@/features/persons/components/persons-table';
import { listPersons } from '@/features/persons/queries';
import { DEFAULT_PERSON_SORT, toPersonSort } from '@/features/persons/schemas';
import { eager } from '@/lib/api/eager';
import { readSearch, toSearchParams } from '@/lib/table/search-params';
import { readTableState } from '@/lib/table/state';

export const metadata: Metadata = { title: 'People' };

/**
 * The subject list.
 *
 * A Server Component that reads its own view state out of the URL and asks the
 * API for exactly that page. Nothing is fetched twice and nothing is filtered in
 * the browser: the table renders what it is given and writes the URL for the
 * next request (§8.1).
 *
 * Every value out of the URL is validated on the way in — `?page=-4` and
 * `?sort=whatever` must produce a sane view rather than a 422 from the API or a
 * negative offset in a query.
 */
export default async function PersonsPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const params = toSearchParams(await searchParams);
  const table = readTableState(params, { sort: DEFAULT_PERSON_SORT });
  const sort = toPersonSort(table.sort);
  const search = readSearch(params);

  // The list is started before the guard is awaited, so the two round trips
  // overlap instead of queueing. `eager` is what makes that safe in front of a
  // guard that can refuse — see its own file.
  const persons = eager(listPersons({ page: table.page, pageSize: table.pageSize, sort, search }));

  // Hiding the navigation entry is not protection; the route asserts the same
  // capability the sidebar filters on, and the API decides independently.
  const user = await requirePermission('person:read_own');
  const page = await persons();

  const canWrite = user.permissions.includes('person:write');

  return (
    <div className="space-y-8">
      <PageHeader
        title="People"
        description="Pseudonymous subjects and the conversations recorded against them. There is no name, email or contact field anywhere in this system."
        actions={canWrite ? <NewPersonButton /> : undefined}
      />

      {/* The table reads the query string through `useSearchParams`, which needs
          a boundary above it. The fallback is the same shape as the table, so
          nothing moves when it resolves. */}
      <Suspense fallback={<SkeletonTable rows={6} columns={6} />}>
        <PersonsTable page={page} canWrite={canWrite} />
      </Suspense>
    </div>
  );
}
