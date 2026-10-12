import { clientDownload, clientFetch, clientRequest, type ClientResponse } from '@/lib/api/client';
import { endpoints } from '@/lib/api/endpoints';

import type {
  ConversationSessionPage,
  PersonPage,
  Report,
  ReportPage,
  ReportRequest,
  ReportsCleared,
} from '@/types/api';

import { type ReportListParams, reportListQuery } from './list';

/**
 * The reports API, as the browser calls it: through `/api/proxy` (ADR-002).
 *
 * Loaded on first use (`hooks.ts`), never with a page: it brings the API
 * client, and the client brings Zod for its environment check — 13 kB the
 * dashboard did not carry before M7 and does not need until something is
 * downloaded or a report is being made.
 */

export function fetchReportPage(params: ReportListParams, signal?: AbortSignal) {
  return clientFetch<ReportPage>(reportListQuery(params), { signal });
}

export function fetchReport(reportId: string, signal?: AbortSignal) {
  return clientFetch<Report>(endpoints.reports.detail(reportId), { signal });
}

/**
 * Ask for a report. 202 when it was recorded now, 200 when `idempotencyKey`
 * had already made one — the same report either way, so a retried click
 * follows the first request's report rather than queueing a second (ADR-072).
 */
export function requestReport(
  body: ReportRequest,
  idempotencyKey: string,
): Promise<ClientResponse<Report>> {
  return clientRequest<Report>(endpoints.reports.create(), {
    method: 'POST',
    json: body,
    idempotencyKey,
  });
}

/**
 * Erase one report, its row and its PDF (ADR-075). The caller's own; anyone's
 * for an Admin. Final: only the audit entry remains.
 */
export async function deleteReport(reportId: string): Promise<void> {
  await clientRequest<void>(endpoints.reports.detail(reportId), { method: 'DELETE' });
}

/** Erase every report the caller asked for — never anyone else's — and say how many. */
export async function clearReports(): Promise<number> {
  return (await clientFetch<ReportsCleared>(endpoints.reports.clear(), { method: 'POST' })).deleted;
}

/**
 * People whose code matches, for the New report dialog: the API's own search
 * over the caller's read scope, so the list offers only people a report could
 * be made about.
 */
export function searchPeople(search: string, signal?: AbortSignal) {
  const query = new URLSearchParams({
    page: '1',
    page_size: '8',
    sort: 'code',
    direction: 'asc',
  });
  if (search) query.set('search', search);
  return clientFetch<PersonPage>(`${endpoints.persons.list()}?${query.toString()}`, { signal });
}

/** One person's conversations, newest first, for the New report dialog. */
export function personConversations(personId: string, signal?: AbortSignal) {
  const query = new URLSearchParams({
    page: '1',
    page_size: '50',
    sort: 'started_at',
    direction: 'desc',
  });
  return clientFetch<ConversationSessionPage>(
    `${endpoints.persons.sessions(personId)}?${query.toString()}`,
    { signal },
  );
}

/** Fetch the PDF and hand it to the browser under the server's file name. */
export async function downloadReport(report: Pick<Report, 'id' | 'filename'>): Promise<void> {
  const file = await clientDownload(endpoints.reports.download(report.id));
  saveFile(file.blob, file.filename ?? report.filename);
}

function saveFile(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.rel = 'noopener';
  document.body.append(link);
  link.click();
  link.remove();
  // Revoked on the next task, not at once: some browsers start the download
  // asynchronously and would find the URL already gone.
  window.setTimeout(() => URL.revokeObjectURL(url), 0);
}
