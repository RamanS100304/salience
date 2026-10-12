'use client';

import { Trash2 } from 'lucide-react';
import dynamic from 'next/dynamic';
import * as React from 'react';

import { Button } from '@/components/ui/button';
import { ApiError } from '@/lib/api/problem';
import { notify } from '@/lib/toast';
import type { Report } from '@/types/api';

import { deletionWarning, reportTitle } from '../describe';
import { useDeleteReport } from '../hooks';

/**
 * The confirmation, loaded when a delete is first asked for: the Reports page
 * drew no dialog before deletion existed, and need not carry one until then.
 */
const ConfirmDialog = dynamic(
  () => import('@/components/shared/confirm-dialog').then((module) => module.ConfirmDialog),
  { ssr: false },
);

/**
 * Erase one report, its row and its PDF, after a confirmation (ADR-075).
 *
 * Offered on the reader's own reports, and on everyone's to an Admin. A report
 * still being made may be erased too; making it stops and leaves no file.
 */
export function DeleteReportButton({ report, viewerId }: { report: Report; viewerId: string }) {
  const [confirming, setConfirming] = React.useState(false);
  // Mounted on the first click and kept, so closing the dialog can animate.
  const [asked, setAsked] = React.useState(false);
  const remove = useDeleteReport();
  const title = reportTitle(report);

  async function handleDelete() {
    try {
      await remove.mutateAsync(report);
    } catch (error) {
      if (error instanceof ApiError && error.code === 'REPORT_NOT_FOUND') {
        // Erased already, from another tab or by an Admin: what was asked is done.
        notify.success('Report already deleted', `${title} is no longer in the list.`);
        return;
      }
      notify.error(
        'The report was not deleted',
        error instanceof ApiError ? error.detailOrMessage : 'Check your connection and try again.',
      );
      // Rethrown so the confirmation stays open, where the reader is looking.
      throw error;
    }
    notify.success('Report deleted', `${title} and its PDF were erased.`);
  }

  return (
    <>
      <Button
        type="button"
        variant="ghost"
        size="icon"
        className="text-muted-foreground hover:text-destructive size-8"
        aria-label={`Delete the report on ${title}`}
        onClick={() => {
          setAsked(true);
          setConfirming(true);
        }}
      >
        <Trash2 aria-hidden />
      </Button>
      {asked ? (
        <ConfirmDialog
          open={confirming}
          onOpenChange={setConfirming}
          title="Delete this report?"
          description={
            <>
              <span className="text-foreground font-medium">{title}</span>.{' '}
              {deletionWarning(report, viewerId)}
            </>
          }
          confirmLabel="Delete report"
          onConfirm={handleDelete}
        />
      ) : null}
    </>
  );
}
