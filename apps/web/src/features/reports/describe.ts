import { addDays, todayIn } from '@/features/analytics/range';
import type {
  ConversationReportRequest,
  PersonReportRequest,
  Report,
  ReportPage,
  ReportStatus,
} from '@/types/api';

/**
 * What the reports surfaces say about a report (M7).
 *
 * Pure functions over the API's `Report`, so every wording rule is unit-tested
 * here rather than found in a browser. The vocabulary is the clinical one
 * (ADR-064): a report is about a **person** or a **conversation**.
 */

/**
 * What a surface asks for, before the reader's zone is added (ADR-065).
 *
 * Spelled out per member: `Omit` does not distribute over a union, and
 * `Omit<ReportRequest, 'timezone'>` would keep only `scope` and silently drop
 * `person_id` and `session_id`.
 */
export type ReportDraft =
  Omit<ConversationReportRequest, 'timezone'> | Omit<PersonReportRequest, 'timezone'>;

/** How often a report still being made is asked about again. */
export const POLL_INTERVAL_MS = 1_500;

/** A report the server is still making: it will change without anyone acting. */
export function isInFlight(status: ReportStatus): boolean {
  return status === 'PENDING' || status === 'GENERATING';
}

/** Whether a page of reports needs following until something on it settles. */
export function anyInFlight(reports: readonly Pick<Report, 'status'>[] | undefined): boolean {
  return (reports ?? []).some((report) => isInFlight(report.status));
}

/** The status as a word. Paired with an icon wherever it is drawn (invariant 6). */
export const STATUS_LABEL: Record<ReportStatus, string> = {
  PENDING: 'Queued',
  GENERATING: 'Being made',
  READY: 'Ready',
  FAILED: 'Failed',
  WITHDRAWN: 'Withdrawn',
};

/** Why a report cannot be downloaded, in a sentence a reader can act on. */
export function unavailableReason(report: Report): string | null {
  switch (report.status) {
    case 'READY':
      return null;
    case 'PENDING':
      return 'Waiting for its turn to be made.';
    case 'GENERATING':
      return 'Being made now. This usually takes a few seconds.';
    case 'FAILED':
      return report.failure ?? 'It could not be made. Ask for it again.';
    case 'WITHDRAWN':
      return 'Withdrawn: the person or conversation it describes was deleted.';
  }
}

const DAY_MONTH = new Intl.DateTimeFormat('en-GB', {
  day: 'numeric',
  month: 'short',
  timeZone: 'UTC',
});
const DAY_MONTH_YEAR = new Intl.DateTimeFormat('en-GB', {
  day: 'numeric',
  month: 'short',
  year: 'numeric',
  timeZone: 'UTC',
});

function isoToUtcDate(iso: string): Date {
  return new Date(`${iso}T00:00:00Z`);
}

/** Inclusive calendar days between two ISO dates. */
export function daysBetween(start: string, end: string): number {
  return Math.round((isoToUtcDate(end).getTime() - isoToUtcDate(start).getTime()) / 86_400_000) + 1;
}

/** "14 Jul – 11 Oct 2026", or across years "28 Dec 2025 – 3 Jan 2026". */
export function describeDates(start: string, end: string): string {
  const from = isoToUtcDate(start);
  const to = isoToUtcDate(end);
  if (start === end) return DAY_MONTH_YEAR.format(to);
  const first =
    from.getUTCFullYear() === to.getUTCFullYear()
      ? DAY_MONTH.format(from)
      : DAY_MONTH_YEAR.format(from);
  return `${first} – ${DAY_MONTH_YEAR.format(to)}`;
}

/** The report's name: the conversation's title, or the person's code. */
export function reportTitle(report: Report): string {
  return report.scope === 'SESSION' ? (report.session_title ?? 'Conversation') : report.person_code;
}

/** The second line: whose conversation, or which dates. */
export function reportSubtitle(report: Report): string {
  if (report.scope === 'SESSION') return `Conversation · ${report.person_code}`;
  if (report.range_start && report.range_end) {
    const days = daysBetween(report.range_start, report.range_end);
    return `Person · ${describeDates(report.range_start, report.range_end)} · ${days} days`;
  }
  return 'Person';
}

/** "3 pages · 109 KB" */
export function describeFile(
  report: Pick<Report, 'page_count' | 'file_size_bytes'>,
): string | null {
  if (report.page_count == null || report.file_size_bytes == null) return null;
  const pages = report.page_count === 1 ? '1 page' : `${report.page_count} pages`;
  return `${pages} · ${formatBytes(report.file_size_bytes)}`;
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/** The ranges a person report can be asked for from the Reports page. */
export const REPORT_RANGES = [
  { id: '30d', label: 'Last 30 days', days: 30 },
  { id: '90d', label: 'Last 90 days', days: 90 },
  { id: '1y', label: 'Last year', days: 365 },
] as const;

export type ReportRangeId = (typeof REPORT_RANGES)[number]['id'];

/**
 * A person report over the last `days` days, ending today in the reader's zone.
 *
 * The dates are sent, not left to the API's default, so what the dialog said
 * ("14 Jul – 11 Oct") is exactly what the report covers, whatever the time
 * between the click and the request.
 */
export function personReportFor(
  personId: string,
  rangeId: ReportRangeId,
  timeZone: string,
  now: Date = new Date(),
): PersonReportRequest {
  const days = REPORT_RANGES.find((range) => range.id === rangeId)?.days ?? 90;
  const end = todayIn(timeZone, now);
  return {
    scope: 'PERSON',
    person_id: personId,
    start_date: addDays(end, -(days - 1)),
    end_date: end,
    timezone: timeZone,
  };
}

// ------------------------------------------------------------- deletion --
// ADR-075: a report is erased, row and PDF, by the person who asked for it, or
// by an Admin (`report:delete_all`); clearing erases only the caller's own.

/** Whether this reader may erase this report. */
export function canDeleteReport(
  report: Pick<Report, 'requested_by'>,
  viewerId: string,
  canDeleteAll: boolean,
): boolean {
  return canDeleteAll || report.requested_by === viewerId;
}

/** What erasing this report means, said before it happens. */
export function deletionWarning(
  report: Pick<Report, 'status' | 'requested_by' | 'requested_by_name'>,
  viewerId: string,
): string {
  const parts = [
    'The report and its PDF are erased for good; only a record that it was deleted is kept.',
  ];
  if (isInFlight(report.status)) parts.push('It is still being made, and making it stops.');
  if (report.requested_by !== viewerId) {
    parts.push(`It is ${report.requested_by_name}’s report, and it goes from their list too.`);
  }
  return parts.join(' ');
}

/** "1 report", "3 reports". */
export function countReports(count: number): string {
  return `${count} report${count === 1 ? '' : 's'}`;
}

/** A page of reports with the erased ones taken out, and its counts to match. */
export function withoutReports(page: ReportPage, gone: (report: Report) => boolean): ReportPage {
  const items = page.items.filter((report) => !gone(report));
  const removed = page.items.length - items.length;
  if (removed === 0) return page;
  const total = Math.max(0, page.meta.total_items - removed);
  const pages = Math.ceil(total / page.meta.page_size);
  return {
    ...page,
    items,
    meta: {
      ...page.meta,
      total_items: total,
      total_pages: pages,
      has_next: page.meta.page < pages,
    },
  };
}

/**
 * The page to show instead when a deletion has emptied the one on screen, or
 * `null` when it still has rows (or is the first page, whose empty state is the
 * honest one). The last page that still exists, not the first: the reader was
 * working near the end of the list.
 */
export function pageAfterDeletion(
  page: Pick<ReportPage, 'items' | 'meta'>,
  current: number,
): number | null {
  if (page.items.length > 0 || current <= 1) return null;
  return Math.max(1, Math.ceil(page.meta.total_items / page.meta.page_size));
}
