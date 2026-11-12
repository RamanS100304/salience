import { Search } from 'lucide-react';
import type { Metadata } from 'next';
import { unstable_rethrow } from 'next/navigation';

import { DisclaimerBanner } from '@/components/shared/disclaimer-banner';
import { EmptyState } from '@/components/shared/empty-state';
import { ErrorState } from '@/components/shared/error-state';
import { PageHeader } from '@/components/shared/page-header';
import { getDisclaimerText } from '@/features/analysis/queries';
import { requirePermission } from '@/features/auth/queries';
import { SearchBox } from '@/features/search/components/search-box';
import { SearchFilters } from '@/features/search/components/search-filters';
import { SearchResults } from '@/features/search/components/search-results';
import { SearchContent, SearchTransition } from '@/features/search/components/search-transition';
import { fromPageSearchParams, hasCriteria, readSearchState } from '@/features/search/params';
import { getSearchFacets, searchMessages } from '@/features/search/queries';
import { eager } from '@/lib/api/eager';
import type { MessageSearchResults, SearchFacets } from '@/types/api';

export const metadata: Metadata = { title: 'Search' };

/**
 * Search (M8, ADR-076): every message the reader can read, by what was said
 * and by what the model and the reviewers found.
 *
 * Rendered on the server from its address, like every list in the app: the
 * words and every facet are in the query string, so a search is a link
 * (`features/search/params`). Each role finds what it may read (ADR-025).
 *
 * With nothing asked, nothing is searched: the page says what it can do
 * instead of listing every message, which on 99,000 of them costs the
 * database a quarter of a second to count (module record §2).
 *
 * No `<Suspense>` boundary and no `loading.tsx` (ADR-074): a change keeps the
 * old results on screen, dimmed, until the new ones arrive.
 */
export default async function SearchPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const state = readSearchState(fromPageSearchParams(await searchParams));
  const asked = hasCriteria(state);

  // Started before the guard is awaited, so the round trips overlap (`eager`).
  const pendingResults = asked ? eager(searchMessages(state)) : null;
  const pendingFacets = eager(getSearchFacets());
  const pendingDisclaimer = getDisclaimerText();
  await requirePermission('person:read_own');

  let results: MessageSearchResults | null = null;
  let failure: unknown = null;
  try {
    results = pendingResults ? await pendingResults() : null;
  } catch (error) {
    unstable_rethrow(error);
    failure = error;
  }

  // A failure here costs the reviewer and tag menus, never the search.
  let facets: SearchFacets | null = null;
  try {
    facets = await pendingFacets();
  } catch (error) {
    unstable_rethrow(error);
  }

  return (
    <div className="space-y-8">
      <PageHeader
        title="Search"
        description="Find messages in every conversation you can read: by the words people used, and by what the model and the reviewers found."
      />

      <SearchTransition>
        <div className="space-y-4">
          <SearchBox state={state} />
          <SearchFilters state={state} facets={facets} />
        </div>

        <SearchContent>
          {!asked ? (
            <EmptyState
              icon={Search}
              title="Search what was said"
              description="Type a word or a phrase, or choose a filter: High risk, awaiting review, an emotion, a reviewer's notes or a tag. Results open the conversation at the message."
            />
          ) : failure !== null || results === null ? (
            <ErrorState
              title="The search could not be run"
              description="Nothing was changed. Try again in a moment; if it keeps failing, the API may be down."
              error={failure}
            />
          ) : (
            <SearchResults state={state} results={results} />
          )}
        </SearchContent>
      </SearchTransition>

      <DisclaimerBanner text={await pendingDisclaimer} />
    </div>
  );
}
