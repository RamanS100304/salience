'use client';

import { useQueryClient } from '@tanstack/react-query';
import { Download, Loader2 } from 'lucide-react';

import { Button, type ButtonProps } from '@/components/ui/button';
import { ApiError } from '@/lib/api/problem';
import { queryKeys } from '@/lib/query/keys';
import { notify } from '@/lib/toast';
import type { Report } from '@/types/api';

import { useDownloadReport } from '../hooks';

/** What a refused download means, for the person who clicked. */
function refusal(error: unknown): { title: string; detail?: string } {
  if (error instanceof ApiError) {
    switch (error.code) {
      case 'REPORT_WITHDRAWN':
        return {
          title: 'This report was withdrawn',
          detail: 'The person or conversation it describes was deleted.',
        };
      case 'REPORT_NOT_READY':
        return { title: 'This report is not ready yet', detail: 'Try again in a moment.' };
      case 'REPORT_FILE_MISSING':
        return {
          title: 'The report’s file is missing',
          detail: 'Ask for the report again to make a new one.',
        };
      default:
        return { title: 'The download failed', detail: error.detailOrMessage };
    }
  }
  return { title: 'The download failed', detail: 'Check your connection and try again.' };
}

/**
 * Download one report's PDF.
 *
 * Fetched rather than linked (`clientDownload`), so a report withdrawn since
 * the list was drawn answers with a toast saying so instead of a page of JSON.
 * Every download is recorded in the audit log by the API.
 */
export function DownloadReportButton({
  report,
  label = 'Download',
  ...props
}: ButtonProps & { report: Pick<Report, 'id' | 'filename'>; label?: string }) {
  const client = useQueryClient();
  const download = useDownloadReport();

  return (
    <Button
      variant="outline"
      size="sm"
      {...props}
      disabled={download.isPending || props.disabled}
      aria-busy={download.isPending}
      onClick={() =>
        download.mutate(report, {
          onError: (error) => {
            const { title, detail } = refusal(error);
            notify.error(title, detail);
            // The status the list shows is out of date; let it catch up.
            void client.invalidateQueries({ queryKey: queryKeys.reports.all });
          },
        })
      }
    >
      {download.isPending ? (
        <Loader2 className="motion-safe:animate-spin" aria-hidden />
      ) : (
        <Download aria-hidden />
      )}
      {label}
    </Button>
  );
}
