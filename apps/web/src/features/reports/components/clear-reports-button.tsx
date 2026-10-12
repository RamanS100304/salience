'use client';

import { Trash2 } from 'lucide-react';
import dynamic from 'next/dynamic';
import * as React from 'react';

import { Button } from '@/components/ui/button';
import { ApiError } from '@/lib/api/problem';
import { notify } from '@/lib/toast';
import type { ReportPage } from '@/types/api';

import { countReports } from '../describe';
import { useClearReports, useReportPage } from '../hooks';
import type { ReportListParams } from '../list';

const ConfirmDialog = dynamic(
  () => import('@/components/shared/confirm-dialog').then((module) => module.ConfirmDialog),
  { ssr: false },
);

/**
 * "Clear my reports": erase every report the reader asked for, at once
 * (ADR-075). Never anyone else's — an Admin clearing her page leaves the
 * reports she can see under Everyone's alone.
 *
 * The count is read from a page of the reader's own reports: the table's own
 * query when the table shows them (one request serves both), a one-row page
 * when an Admin is looking at everyone's. Either follows deletions and new
 * reports as the table does. Hidden when there is nothing to clear.
 */
export function ClearReportsButton({
  own,
  initial,
  viewerId,
}: {
  /** A page of the reader's own reports, whose total is what clearing erases. */
  own: ReportListParams;
  initial: ReportPage;
  viewerId: string;
}) {
  const [confirming, setConfirming] = React.useState(false);
  const [asked, setAsked] = React.useState(false);
  const count = useReportPage(own, initial).data.meta.total_items;
  const clear = useClearReports(viewerId);

  async function handleClear() {
    let deleted: number;
    try {
      deleted = await clear.mutateAsync();
    } catch (error) {
      notify.error(
        'Your reports were not cleared',
        error instanceof ApiError ? error.detailOrMessage : 'Check your connection and try again.',
      );
      throw error;
    }
    notify.success(
      'Reports cleared',
      deleted === 0
        ? 'There were none left to erase.'
        : `${countReports(deleted)} and their PDFs were erased.`,
    );
  }

  if (count === 0 && !confirming) return null;

  return (
    <>
      <Button
        type="button"
        variant="outline"
        onClick={() => {
          setAsked(true);
          setConfirming(true);
        }}
      >
        <Trash2 aria-hidden />
        Clear my reports
      </Button>
      {asked ? (
        <ConfirmDialog
          open={confirming}
          onOpenChange={setConfirming}
          title="Clear all your reports?"
          description={
            <>
              All {countReports(count)} you asked for, and their PDFs, are erased for good — any
              still being made stop. Only a record that they were cleared is kept. Reports other
              people asked for are not touched.
            </>
          }
          confirmLabel={count === 1 ? 'Clear 1 report' : `Clear ${count} reports`}
          onConfirm={handleClear}
        />
      ) : null}
    </>
  );
}
