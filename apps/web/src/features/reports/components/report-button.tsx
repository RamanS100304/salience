'use client';

import { FileDown } from 'lucide-react';
import dynamic from 'next/dynamic';
import * as React from 'react';

import { Button, type ButtonProps } from '@/components/ui/button';

import type { ReportDraft } from '../describe';

const loadDialog = () => import('./report-dialog');

/**
 * The dialog — Radix's focus trap and scroll lock, the request and the
 * follow-up — loads when it is first wanted, not with every page that offers a
 * report. Measured in M7: drawn eagerly, it added 54 kB to the person timeline
 * and 57 kB to a conversation's figures, for a button most visits never press.
 */
const ReportDialog = dynamic(() => loadDialog().then((module) => module.ReportDialog), {
  ssr: false,
});

/**
 * "PDF report" on a page that already knows what the report is about: a
 * conversation, or a person over the range on screen.
 *
 * The page composes this (frontend invariant 11): it passes the request and
 * the words that describe it, and nothing about the page leaks in here. Every
 * role may ask for a report on what it can read (`report:generate` is
 * baseline, ADR-072), so the button needs no permission check of its own.
 */
export function ReportButton({
  draft,
  title,
  description,
  label = 'PDF report',
  ...props
}: ButtonProps & {
  draft: ReportDraft;
  title: string;
  description: React.ReactNode;
  label?: string;
}) {
  const [open, setOpen] = React.useState(false);
  // Mounted on the first press and kept, so closing can animate and a second
  // opening is instant.
  const [wanted, setWanted] = React.useState(false);

  return (
    <>
      <Button
        variant="outline"
        // Start fetching the dialog's code as soon as the reader points at the
        // button, so it is usually there before the click lands.
        onPointerEnter={() => void loadDialog()}
        onFocus={() => void loadDialog()}
        onClick={() => {
          setWanted(true);
          setOpen(true);
        }}
        {...props}
      >
        <FileDown aria-hidden />
        {label}
      </Button>
      {wanted ? (
        <ReportDialog
          open={open}
          onOpenChange={setOpen}
          title={title}
          description={description}
          request={draft}
        />
      ) : null}
    </>
  );
}
