import 'server-only';

import { endpoints } from '@/lib/api/endpoints';
import { serverFetch } from '@/lib/api/server';
import type { Vocabulary } from '@/types/api';

/**
 * The decision-support notice, as the API words it.
 *
 * `GET /meta/vocabulary` is the source of truth for the sentence because the
 * same one has to appear in every export (§11). Fetched on the server with the
 * page, so the notice paints with the workspace.
 *
 * Returns `undefined` rather than throwing when the call fails: the notice
 * falls back to the constant in `lib/constants.ts`, which is kept identical, so
 * a failed request can never leave an analysis surface without it.
 */
export async function getDisclaimerText(): Promise<string | undefined> {
  try {
    const vocabulary = await serverFetch<Vocabulary>(endpoints.vocabulary());
    return vocabulary.disclaimer;
  } catch {
    return undefined;
  }
}
