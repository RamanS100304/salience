import { endpoints } from '@/lib/api/endpoints';

/**
 * Which page of the report history a surface shows, and its address. Shared
 * by the server read (`queries.ts`) and the client follow-up (`hooks.ts`), and
 * free of the API client, so importing it costs a page nothing.
 */

export interface ReportListParams {
  page: number;
  pageSize: number;
  /** Everyone's reports, which the API grants only to `report:read_all`. */
  everyone: boolean;
}

/**
 * The dashboard's "Latest reports": the reader's own five newest. Defined here,
 * not beside the component, because the server page asks for the same page
 * and a value exported from a client module is not a value on the server.
 */
export const LATEST_REPORTS: ReportListParams = { page: 1, pageSize: 5, everyone: false };

export function reportListQuery(params: ReportListParams): string {
  const query = new URLSearchParams({
    page: String(params.page),
    page_size: String(params.pageSize),
  });
  if (params.everyone) query.set('everyone', 'true');
  return `${endpoints.reports.list()}?${query.toString()}`;
}
