import type { Metadata } from 'next';
import { unstable_rethrow } from 'next/navigation';

import { ErrorState } from '@/components/shared/error-state';
import { PageHeader } from '@/components/shared/page-header';
import { AuditEntries } from '@/features/audit/components/audit-entries';
import { AuditFilters } from '@/features/audit/components/audit-filters';
import { AuditContent, AuditTransition } from '@/features/audit/components/audit-transition';
import { readAuditState } from '@/features/audit/params';
import { listAuditActors, listAuditEntries } from '@/features/audit/queries';
import { getCurrentUser, requirePermission } from '@/features/auth/queries';
import { fromPageSearchParams } from '@/features/search/params';
import { eager } from '@/lib/api/eager';
import type { AuditActors, AuditEntryPage } from '@/types/api';

/**
 * The tab says "Page not found" to anyone the page refuses, as the page does:
 * a title naming the page would confirm an administrative surface the page
 * itself does not (M2 §7). Found rehearsing on Raman's app. `getCurrentUser`
 * is request-cached, so this costs no second `/auth/me`.
 */
export async function generateMetadata(): Promise<Metadata> {
  const user = await getCurrentUser();
  return { title: user.permissions.includes('audit:read') ? 'Audit log' : 'Page not found' };
}

/**
 * The audit log (ADR-082): who did what in Salience, and when. Admin only.
 *
 * Rendered on the server from its address, like every list in the app: who,
 * what, the days and the page are in the query string, so a view of the
 * trail is a link (`features/audit/params`). Read-only; reading it is not
 * recorded.
 *
 * No `<Suspense>` boundary and no `loading.tsx` (frontend invariant 20): a
 * change keeps the old entries on screen, dimmed, until the new ones arrive.
 */
export default async function AuditLogPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const state = readAuditState(fromPageSearchParams(await searchParams));

  // Started before the guard is awaited, so the round trips overlap (`eager`).
  // Safe: the API refuses both to anyone without `audit:read`.
  const pendingEntries = eager(listAuditEntries(state));
  const pendingActors = eager(listAuditActors());
  // Hiding the navigation entry is not protection; the route asserts the
  // same capability the sidebar filters on, and the API decides independently.
  await requirePermission('audit:read');

  let entries: AuditEntryPage | null = null;
  let failure: unknown = null;
  try {
    entries = await pendingEntries();
  } catch (error) {
    unstable_rethrow(error);
    failure = error;
  }

  // A failure here costs the "who" list, never the entries.
  let actors: AuditActors | null = null;
  try {
    actors = await pendingActors();
  } catch (error) {
    unstable_rethrow(error);
  }

  return (
    <div className="space-y-8">
      <PageHeader
        title="Audit log"
        description="Who did what in Salience, and when: sign-ins, changes to people and conversations, analyses, notes and reports. Newest first. Only administrators can see this page."
      />

      <AuditTransition>
        <AuditFilters state={state} actors={actors} />

        <AuditContent>
          {failure !== null || entries === null ? (
            <ErrorState
              title="The audit log could not be loaded"
              description="Nothing was changed. Try again in a moment; if it keeps failing, the API may be down."
              error={failure}
            />
          ) : (
            <AuditEntries state={state} page={entries} />
          )}
        </AuditContent>
      </AuditTransition>
    </div>
  );
}
