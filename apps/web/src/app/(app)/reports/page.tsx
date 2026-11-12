import type { Metadata } from 'next';

import { PageHeader } from '@/components/shared/page-header';
import { requirePermission } from '@/features/auth/queries';
import { ClearReportsButton } from '@/features/reports/components/clear-reports-button';
import { NewReportButton } from '@/features/reports/components/new-report-button';
import { ReportsTable } from '@/features/reports/components/reports-table';
import { WhoseReports } from '@/features/reports/components/whose-reports';
import { listReports } from '@/features/reports/queries';
import { eager } from '@/lib/api/eager';
import { toSearchParams } from '@/lib/table/search-params';
import { readTableState } from '@/lib/table/state';

export const metadata: Metadata = { title: 'Reports' };

/** `?everyone=true`: an Admin's view of every user's reports (ADR-072). */
const EVERYONE_PARAM = 'everyone';

/** The one-row page of the reader's own reports whose total "Clear my reports" erases. */
const OWN_COUNT = { page: 1, pageSize: 1, everyone: false } as const;

/**
 * The report history (M7, architecture §10).
 *
 * Every role may make and download reports about what it can read
 * (`report:generate` is baseline), and each sees their own. An Admin, who
 * holds `report:read_all`, may switch to everyone's. The page and the switch
 * are in the address, so a view can be sent as it is.
 *
 * Rendered on the server; `ReportsTable` then follows the page only while a
 * report on it is being made.
 *
 * Every reader may erase their own reports, one at a time or all at once; an
 * Admin (`report:delete_all`) may also erase anyone's, row by row (ADR-075).
 * Clearing is always the reader's own.
 */
export default async function ReportsPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const params = toSearchParams(await searchParams);
  const table = readTableState(params, { sort: null });
  const askedForEveryone = params.get(EVERYONE_PARAM) === 'true';

  // Started before the guard is awaited, so the two round trips overlap. Safe
  // to ask with `everyone` before knowing the role: the API answers it only
  // for `report:read_all` and returns the caller's own otherwise.
  const list = { page: table.page, pageSize: table.pageSize, everyone: askedForEveryone };
  const pendingPage = eager(listReports(list));
  // Only the Admin's Everyone's view needs a separate count of her own; any
  // other view's total is it. Asked for alongside, not after.
  const pendingOwn = askedForEveryone ? eager(listReports(OWN_COUNT)) : null;

  // Hiding the navigation entry is not protection; the route asserts the same
  // capability the sidebar filters on, and the API decides independently.
  const user = await requirePermission('report:generate');
  const canSeeEveryone = user.permissions.includes('report:read_all');
  const everyone = askedForEveryone && canSeeEveryone;
  const canDeleteAll = user.permissions.includes('report:delete_all');
  const page = await pendingPage();
  // `everyone` was asked for but not granted: the page is the reader's own.
  const own = pendingOwn && everyone ? { params: OWN_COUNT, page: await pendingOwn() } : null;

  return (
    <div className="space-y-8">
      <PageHeader
        title="Reports"
        description="PDF reports on a conversation, or on a person over a range. Each is made on the server in a few seconds, and stays here to download again."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <ClearReportsButton
              own={own?.params ?? list}
              initial={own?.page ?? page}
              viewerId={user.id}
            />
            <NewReportButton />
          </div>
        }
      />

      {/* No <Suspense> around the table (nor, since M8, on /persons). With one, a
          navigation to this route with another query string (the Admin's
          switch) stuck 9 times in 40 on Next 15.5 — its request aborted and
          its transition left pending — and 0 in 80 without (ADR-074). A
          dynamic route does not need the boundary for `useSearchParams`. */}
      <ReportsTable
        params={list}
        initial={page}
        showRequester={everyone}
        toolbar={canSeeEveryone ? <WhoseReports everyone={everyone} /> : undefined}
        viewerId={user.id}
        canDeleteAll={canDeleteAll}
      />
    </div>
  );
}
