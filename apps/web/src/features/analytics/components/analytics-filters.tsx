'use client';

import { CalendarRange, Globe2 } from 'lucide-react';
import { usePathname, useSearchParams } from 'next/navigation';
import { useId, useState } from 'react';

import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { cn } from '@/lib/utils';
import type { AnalyticsRange, Granularity } from '@/types/api';

import {
  GRANULARITIES,
  GRANULARITY_LABELS,
  RANGE_PRESETS,
  type RangeSelection,
  describeRange,
  hrefWith,
  isIsoDate,
  readGranularity,
  readRange,
} from '../range';
import { useAnalyticsNavigation } from './analytics-transition';

/**
 * The one row of controls above every analytics page.
 *
 * Date range first, as presets (7, 30, 90 days, a year) with a custom range
 * behind them; then, where a page offers it, how the trend is bucketed. Every
 * control writes the address, so the view a person is looking at is the view
 * they can send. The resolved range — the days the server actually used, and
 * the zone it drew them in — is printed beside the controls, so "last 30 days"
 * is never ambiguous.
 */
export function AnalyticsFilters({
  range,
  showGranularity = false,
}: {
  range: AnalyticsRange;
  showGranularity?: boolean;
}) {
  const pathname = usePathname();
  const params = useSearchParams();
  const { navigate, pending } = useAnalyticsNavigation();
  const selection = readRange(params);
  const granularity = readGranularity(params);
  const [custom, setCustom] = useState(selection.kind === 'custom');

  const go = (change: { range?: RangeSelection; granularity?: Granularity | null }) =>
    navigate(hrefWith(pathname, params, change));

  return (
    <section aria-label="Range" className="space-y-3">
      <div className="flex flex-wrap items-center gap-3">
        <Segmented label="Date range">
          {RANGE_PRESETS.map((preset) => (
            <SegmentButton
              key={preset.id}
              active={!custom && selection.kind === 'preset' && selection.preset === preset.id}
              onClick={() => {
                setCustom(false);
                go({ range: { kind: 'preset', preset: preset.id } });
              }}
            >
              {preset.label}
            </SegmentButton>
          ))}
          <SegmentButton active={custom} onClick={() => setCustom(true)}>
            <CalendarRange aria-hidden className="size-3.5" />
            Custom
          </SegmentButton>
        </Segmented>

        {showGranularity ? (
          <Segmented label="Group the trend by">
            <SegmentButton active={!granularity} onClick={() => go({ granularity: null })}>
              Auto
            </SegmentButton>
            {GRANULARITIES.map((g) => (
              <SegmentButton
                key={g}
                active={granularity === g}
                onClick={() => go({ granularity: g })}
              >
                {GRANULARITY_LABELS[g]}
              </SegmentButton>
            ))}
          </Segmented>
        ) : null}

        <p className="text-muted-foreground flex items-center gap-1.5 text-xs" aria-live="polite">
          <span className="text-foreground font-medium">{describeRange(range)}</span>
          <span aria-hidden>·</span>
          <span>{GRANULARITY_LABELS[range.granularity].toLowerCase()}</span>
          <span aria-hidden>·</span>
          <Globe2 aria-hidden className="size-3.5" />
          <span>Days in {range.timezone}</span>
          {pending ? <span className="sr-only">Loading the new range</span> : null}
        </p>
      </div>

      {custom ? (
        <CustomRange
          key={`${range.start_date}-${range.end_date}`}
          initialFrom={range.start_date}
          initialTo={range.end_date}
          maxDays={range.max_days}
          onApply={(from, to) => go({ range: { kind: 'custom', from, to } })}
        />
      ) : null}
    </section>
  );
}

function CustomRange({
  initialFrom,
  initialTo,
  maxDays,
  onApply,
}: {
  initialFrom: string;
  initialTo: string;
  maxDays: number;
  onApply: (from: string, to: string) => void;
}) {
  const [from, setFrom] = useState(initialFrom);
  const [to, setTo] = useState(initialTo);
  const fromId = useId();
  const toId = useId();
  const errorId = useId();

  const days =
    isIsoDate(from) && isIsoDate(to)
      ? Math.round((Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`)) / 86_400_000) +
        1
      : null;
  const problem =
    days === null
      ? 'Choose both dates.'
      : days < 1
        ? 'The range must end on or after the day it starts.'
        : days > maxDays
          ? `A range can cover at most ${maxDays} days; this one covers ${days}.`
          : null;

  return (
    <form
      className="border-border bg-surface/60 flex flex-wrap items-end gap-3 rounded-xl border p-3"
      onSubmit={(event) => {
        event.preventDefault();
        if (!problem) onApply(from, to);
      }}
    >
      <div className="space-y-1">
        <Label htmlFor={fromId} className="text-xs">
          From
        </Label>
        <Input
          id={fromId}
          type="date"
          value={from}
          max={to || undefined}
          onChange={(e) => setFrom(e.target.value)}
          className="h-9 w-40"
          aria-describedby={problem ? errorId : undefined}
        />
      </div>
      <div className="space-y-1">
        <Label htmlFor={toId} className="text-xs">
          To
        </Label>
        <Input
          id={toId}
          type="date"
          value={to}
          min={from || undefined}
          onChange={(e) => setTo(e.target.value)}
          className="h-9 w-40"
          aria-describedby={problem ? errorId : undefined}
        />
      </div>
      <Button type="submit" size="sm" disabled={problem !== null}>
        Apply
      </Button>
      <p id={errorId} className={cn('text-xs', problem ? 'text-muted-foreground' : 'sr-only')}>
        {problem ?? `${days} days, both ends included.`}
      </p>
    </form>
  );
}

function Segmented({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div
      role="group"
      aria-label={label}
      className="border-border bg-surface-elevated inline-flex flex-wrap rounded-lg border p-0.5"
    >
      {children}
    </div>
  );
}

function SegmentButton({
  active,
  onClick,
  children,
}: {
  active: boolean;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      className={cn(
        'focus-visible:ring-ring/40 inline-flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2',
        active
          ? 'bg-background text-foreground shadow-sm'
          : 'text-muted-foreground hover:text-foreground',
      )}
    >
      {children}
    </button>
  );
}
