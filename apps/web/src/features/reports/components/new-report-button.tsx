'use client';

import { Plus } from 'lucide-react';
import dynamic from 'next/dynamic';
import * as React from 'react';

import { Button } from '@/components/ui/button';

const loadDialog = () => import('./new-report-dialog');

/** Loaded on first use, for the reason `ReportButton` gives. */
const NewReportDialog = dynamic(() => loadDialog().then((module) => module.NewReportDialog), {
  ssr: false,
});

/**
 * "New report" on the Reports page, where nothing is chosen yet: find a person
 * by their code, then ask about them over a recent range, or about one of their
 * conversations.
 *
 * The person and conversation pages have their own button with the source
 * already fixed (`ReportButton`); this is the way in for someone who starts
 * from the report history instead.
 */
export function NewReportButton() {
  const [open, setOpen] = React.useState(false);
  return (
    <>
      <Button
        onPointerEnter={() => void loadDialog()}
        onFocus={() => void loadDialog()}
        onClick={() => setOpen(true)}
      >
        <Plus aria-hidden />
        New report
      </Button>
      {/* Unmounted on close: a new report starts from a blank choice. */}
      {open ? <NewReportDialog open={open} onOpenChange={setOpen} /> : null}
    </>
  );
}
