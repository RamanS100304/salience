import 'server-only';

import { endpoints } from '@/lib/api/endpoints';
import { serverFetch } from '@/lib/api/server';
import type { ActiveModels, ModelInformation } from '@/types/api';

/**
 * Everything the Model information page shows, in two reads started together
 * (M9, ADR-080): the models' names and versions from `GET /models`, as the
 * analysis workspace compares them, and what the running provider says about
 * them — cut-offs, emotion meanings, limitations — from `/models/information`.
 *
 * Nothing the page says about the models is written in the web app. A retrained
 * model with a new card changes this page when the API restarts, and nothing
 * here.
 */
export interface ModelInformationPageData {
  readonly active: ActiveModels;
  readonly information: ModelInformation;
}

export async function getModelInformation(): Promise<ModelInformationPageData> {
  const [active, information] = await Promise.all([
    serverFetch<ActiveModels>(endpoints.models.active()),
    serverFetch<ModelInformation>(endpoints.models.information()),
  ]);
  return { active, information };
}
