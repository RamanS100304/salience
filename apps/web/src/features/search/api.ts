import { clientFetch } from '@/lib/api/client';
import { endpoints } from '@/lib/api/endpoints';
import type { QuickSearch } from '@/types/api';

/**
 * The command palette's search, as the browser calls it: through `/api/proxy`
 * (ADR-002). Loaded on first use (`hooks.ts`), so a page whose palette is never
 * typed into carries none of the API client (ADR-073).
 */
export function fetchQuickSearch(q: string, signal?: AbortSignal): Promise<QuickSearch> {
  return clientFetch<QuickSearch>(`${endpoints.search.quick()}?${new URLSearchParams({ q })}`, {
    signal,
  });
}
