'use client';

import { ChevronDown, Wrench } from 'lucide-react';
import * as React from 'react';

import { cn } from '@/lib/utils';
import { useUiStore } from '@/stores/ui-store-provider';

import { useAnalysis } from '../context';

/**
 * The figures behind a finding, for the people who run the models (M6 review).
 *
 * The inspector's default view is the clinical one: levels and emotions as
 * words, highlighted words, notes. Confidences, word weights, model versions
 * and the analysis history matter to someone judging the models, not to someone
 * reading a conversation, so they sit here — collapsed, and offered only to a
 * viewer who may run analyses (`showTechnical`). Renders nothing for anyone
 * else.
 *
 * Whether it is open is shell state (`technicalDetailsOpen`), so it stays open
 * from one message to the next.
 */
export function TechnicalDetails({ children }: { children: React.ReactNode }) {
  const { showTechnical } = useAnalysis();
  const open = useUiStore((state) => state.technicalDetailsOpen);
  const setOpen = useUiStore((state) => state.setTechnicalDetailsOpen);
  const panelId = React.useId();

  if (!showTechnical) return null;

  return (
    <section aria-label="Technical details" className="border-border rounded-lg border">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen(!open)}
        className="hover:bg-accent/30 focus-visible:ring-ring/50 flex w-full items-center gap-2 rounded-lg px-3 py-2.5 text-left text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2"
      >
        <Wrench className="text-muted-foreground size-4" aria-hidden />
        Technical details
        <span className="text-muted-foreground text-xs font-normal">
          Confidence, word weights, models
        </span>
        <ChevronDown
          className={cn(
            'text-muted-foreground ml-auto size-4 shrink-0 transition-transform',
            open && 'rotate-180',
          )}
          aria-hidden
        />
      </button>

      {open ? (
        <div id={panelId} className="border-border space-y-5 border-t px-3 py-3">
          {children}
        </div>
      ) : null}
    </section>
  );
}

/** One titled group inside the details. */
export function TechnicalGroup({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="space-y-2.5">
      <h4 className="text-muted-foreground text-xs font-medium uppercase tracking-wide">{title}</h4>
      {children}
    </div>
  );
}
