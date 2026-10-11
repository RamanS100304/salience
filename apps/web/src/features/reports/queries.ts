import 'server-only';

import { serverFetch } from '@/lib/api/server';
import type { ReportPage } from '@/types/api';

import { type ReportListParams, reportListQuery } from './list';

/**
 * Server-side reads for the reports surfaces (M7).
 *
 * First paint is a Server Component (§8.1): the Reports page and the
 * dashboard's "Latest reports" render the page the API returns, and the client
 * then follows it (`useReportPage`) only while a report on it is being made.
 */

export async function listReports(params: ReportListParams): Promise<ReportPage> {
  return serverFetch<ReportPage>(reportListQuery(params));
}
