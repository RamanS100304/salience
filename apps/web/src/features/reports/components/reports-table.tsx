'use client';

import { FileText, MessagesSquare, UserRound } from 'lucide-react';
import Link from 'next/link';
import { usePathname, useRouter, useSearchParams } from 'next/navigation';
import * as React from 'react';

import { useReaderTimeZone } from '@/components/layout/reader-time-zone';
import { DataTable, type DataTableColumn } from '@/components/shared/data-table';
import { EmptyState } from '@/components/shared/empty-state';
import { formatDateTime } from '@/lib/format';
import { pagePatch, patchQuery } from '@/lib/table/state';
import type { Report, ReportPage } from '@/types/api';

import type { ReportListParams } from '../list';
import {
  canDeleteReport,
  describeFile,
  pageAfterDeletion,
  reportSubtitle,
  reportTitle,
  unavailableReason,
} from '../describe';
import { useReportPage } from '../hooks';

import { DeleteReportButton } from './delete-report-button';
import { DownloadReportButton } from './download-report-button';
import { ReportStatusBadge } from './report-status-badge';

/**
 * The report history (M7): the caller's own, or — for an Admin who asks —
 * everyone's (ADR-072).
 *
 * The server renders the page; this follows it while a report on it is still
 * being made (`useReportPage`), so a row turns from "Being made" to "Ready"
 * without a reload and stops asking once nothing is in flight.
 *
 * Each row the reader may erase — their own, or any for an Admin
 * (`report:delete_all`, ADR-075) — has a Delete beside its Download.
 */
export function ReportsTable({
  params,
  initial,
  showRequester,
  toolbar,
  viewerId,
  canDeleteAll,
}: {
  params: ReportListParams;
  initial: ReportPage;
  /** Whose report each row is, when the page holds more than the reader's. */
  showRequester: boolean;
  toolbar?: React.ReactNode;
  viewerId: string;
  canDeleteAll: boolean;
}) {
  const timeZone = useReaderTimeZone();
  const page = useReportPage(params, initial);
  const data = page.data;

  // A deletion that empties a later page moves the reader back to the last
  // page that still has rows, rather than leave "No reports yet" over a
  // history that is not empty.
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const fallback = pageAfterDeletion(data, params.page);
  React.useEffect(() => {
    if (fallback === null) return;
    const query = patchQuery(searchParams, pagePatch(fallback));
    router.replace(query ? `${pathname}?${query}` : pathname, { scroll: false });
  }, [fallback, pathname, router, searchParams]);

  const columns: DataTableColumn<Report>[] = [
    {
      id: 'report',
      header: 'Report',
      pinned: true,
      cell: (report) => {
        const Icon = report.scope === 'SESSION' ? MessagesSquare : UserRound;
        return (
          <div className="flex min-w-[12rem] items-start gap-3">
            <Icon className="text-muted-foreground mt-0.5 size-4 shrink-0" aria-hidden />
            <div className="min-w-0">
              <p className="truncate font-medium">{reportTitle(report)}</p>
              <p className="text-muted-foreground truncate text-xs">{reportSubtitle(report)}</p>
            </div>
          </div>
        );
      },
    },
    {
      id: 'status',
      header: 'Status',
      pinned: true,
      cell: (report) => {
        const reason = report.status === 'READY' ? null : unavailableReason(report);
        return (
          <div className="max-w-[18rem] space-y-1">
            <ReportStatusBadge status={report.status} />
            {reason && report.status !== 'PENDING' && report.status !== 'GENERATING' ? (
              <p className="text-muted-foreground text-xs leading-snug">{reason}</p>
            ) : null}
          </div>
        );
      },
    },
    {
      id: 'requested',
      header: 'Asked for',
      cell: (report) => (
        <div className="whitespace-nowrap text-sm">
          {formatDateTime(report.created_at, timeZone)}
          {showRequester ? (
            <p className="text-muted-foreground text-xs">by {report.requested_by_name}</p>
          ) : null}
        </div>
      ),
    },
    {
      id: 'file',
      header: 'File',
      cell: (report) => (
        <span className="text-muted-foreground whitespace-nowrap text-sm">
          {describeFile(report) ?? '—'}
        </span>
      ),
    },
    {
      id: 'actions',
      header: 'Actions',
      srOnlyHeader: true,
      pinned: true,
      align: 'right',
      cell: (report) => (
        <div className="flex items-center justify-end gap-1">
          {report.downloadable ? (
            <DownloadReportButton
              report={report}
              aria-label={`Download the report on ${reportTitle(report)}`}
            />
          ) : null}
          {canDeleteReport(report, viewerId, canDeleteAll) ? (
            <DeleteReportButton report={report} viewerId={viewerId} />
          ) : null}
        </div>
      ),
    },
  ];

  return (
    <DataTable
      caption="Reports, newest first"
      columns={columns}
      rows={data.items}
      rowKey={(report) => report.id}
      total={data.meta.total_items}
      error={page.isError && !page.data ? page.error : undefined}
      columnVisibility={false}
      toolbar={toolbar}
      empty={
        <EmptyState
          icon={FileText}
          variant="bare"
          title="No reports yet"
          description={
            <>
              Make one here with <strong>New report</strong>, or from a person’s timeline or a
              conversation with <strong>PDF report</strong>.
            </>
          }
          action={
            <Link
              href="/persons"
              className="text-primary text-sm underline-offset-4 hover:underline"
            >
              Go to People
            </Link>
          }
        />
      }
    />
  );
}
