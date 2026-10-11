'use client';

import { ArrowRight, FileText } from 'lucide-react';
import Link from 'next/link';

import { useReaderTimeZone } from '@/components/layout/reader-time-zone';
import { EmptyState } from '@/components/shared/empty-state';
import { Button } from '@/components/ui/button';
import { formatDateTime } from '@/lib/format';
import type { ReportPage } from '@/types/api';

import { LATEST_REPORTS } from '../list';
import { reportSubtitle, reportTitle } from '../describe';
import { useReportPage } from '../hooks';

import { DownloadReportButton } from './download-report-button';
import { ReportStatusBadge } from './report-status-badge';

/**
 * The dashboard's "Latest reports": the reader's own five newest, each with its
 * status and, once ready, a download. Followed while one is being made, like
 * the Reports page.
 */
export function LatestReports({ initial }: { initial: ReportPage }) {
  const timeZone = useReaderTimeZone();
  const page = useReportPage(LATEST_REPORTS, initial);
  const reports = page.data.items;

  return (
    <section aria-labelledby="latest-reports" className="space-y-3">
      <div className="flex items-center justify-between gap-3">
        <h2 id="latest-reports" className="text-base font-semibold tracking-tight">
          Latest reports
        </h2>
        {page.data.meta.total_items > 0 ? (
          <Button asChild variant="ghost" size="sm">
            <Link href="/reports">
              All reports
              <ArrowRight aria-hidden />
            </Link>
          </Button>
        ) : null}
      </div>

      {reports.length === 0 ? (
        <EmptyState
          icon={FileText}
          title="No reports yet"
          description="Make a PDF of a conversation, or of a person over a range, with PDF report on their page."
        />
      ) : (
        <ul className="border-border divide-border bg-surface/40 divide-y rounded-xl border">
          {reports.map((report) => (
            <li key={report.id} className="flex flex-wrap items-center gap-3 px-4 py-3">
              <div className="min-w-[12rem] flex-1">
                <p className="truncate text-sm font-medium">{reportTitle(report)}</p>
                <p className="text-muted-foreground truncate text-xs">
                  {reportSubtitle(report)} · {formatDateTime(report.created_at, timeZone)}
                </p>
              </div>
              <ReportStatusBadge status={report.status} />
              {report.downloadable ? (
                <DownloadReportButton
                  report={report}
                  aria-label={`Download the report on ${reportTitle(report)}`}
                />
              ) : null}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
