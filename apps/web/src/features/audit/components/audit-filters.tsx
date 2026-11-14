'use client';

import * as React from 'react';

import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectSeparator,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { ROLE_LABELS } from '@/features/analysis/notes';
import { isIsoDate } from '@/features/search/params';
import type { AuditActors } from '@/types/api';

import { NO_ACCOUNT_LABELS } from '../describe';
import {
  type AuditState,
  isFiltered,
  parseWhat,
  parseWho,
  renewalsChoosable,
  whatValue,
  whoValue,
  withChange,
  withoutFilters,
} from '../params';
import { ACTION_GROUPS, ACTION_LABELS } from '../vocabulary';
import { useAuditNavigation } from './audit-transition';

/** A Radix Select item cannot have an empty value; this one means "no filter". */
const ALL = 'all';

/**
 * Who, what and when (ADR-082).
 *
 * "Who" lists the accounts that appear in the trail by name and role, then the
 * two kinds of entry no account made. "What" lists the groups, each of which
 * may be chosen whole, with its actions under it. The dates are local days in
 * the reader's zone, as on Search. The automatic sign-in renewals are hidden
 * unless switched on; the switch is offered only where it changes something.
 */
export function AuditFilters({
  state,
  actors,
}: {
  state: AuditState;
  /** `null` when the list could not be loaded: "who" then offers no-account entries only. */
  actors: AuditActors | null;
}) {
  const { go } = useAuditNavigation();
  const set = (change: Partial<AuditState>) => go(withChange(state, change));

  return (
    <section aria-label="Filters" className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <WhoSelect state={state} actors={actors} onChange={(who) => set({ who })} />
        <WhatSelect state={state} onChange={(what) => set({ what })} />
        <AuditDateRange state={state} onChange={set} />
      </div>

      <div className="flex min-h-8 flex-wrap items-center gap-x-4 gap-y-2">
        {renewalsChoosable(state.what) ? (
          <RenewalsSwitch checked={state.renewals} onChange={(renewals) => set({ renewals })} />
        ) : null}
        {isFiltered(state) ? (
          <Button variant="ghost" size="sm" onClick={() => go(withoutFilters(state))}>
            Clear filters
          </Button>
        ) : null}
      </div>
    </section>
  );
}

function WhoSelect({
  state,
  actors,
  onChange,
}: {
  state: AuditState;
  actors: AuditActors | null;
  onChange: (who: AuditState['who']) => void;
}) {
  const current = state.who ? whoValue(state.who) : ALL;
  const accounts = actors?.accounts ?? [];
  const listed =
    state.who?.kind !== 'account' || accounts.some((account) => account.id === current);
  return (
    <Select
      value={current}
      onValueChange={(value) => onChange(parseWho(value === ALL ? null : value))}
    >
      <SelectTrigger aria-label="Who" className="h-8 w-full text-xs sm:w-[15rem]">
        <span className="text-muted-foreground shrink-0">Who</span>
        <span className="min-w-0 flex-1 truncate text-left">
          <SelectValue />
        </span>
      </SelectTrigger>
      <SelectContent>
        <SelectItem value={ALL}>Everyone</SelectItem>
        {accounts.length > 0 || !listed ? <SelectSeparator /> : null}
        {accounts.map((account) => (
          <SelectItem key={account.id} value={account.id}>
            {account.full_name} · {ROLE_LABELS[account.role]}
          </SelectItem>
        ))}
        {!listed ? <SelectItem value={current}>An account not in the list</SelectItem> : null}
        <SelectSeparator />
        <SelectItem value="anonymous">{NO_ACCOUNT_LABELS.anonymous}</SelectItem>
        <SelectItem value="system">{NO_ACCOUNT_LABELS.system} itself</SelectItem>
      </SelectContent>
    </Select>
  );
}

function WhatSelect({
  state,
  onChange,
}: {
  state: AuditState;
  onChange: (what: AuditState['what']) => void;
}) {
  const current = state.what ? whatValue(state.what) : ALL;
  return (
    <Select
      value={current}
      onValueChange={(value) => onChange(parseWhat(value === ALL ? null : value))}
    >
      <SelectTrigger aria-label="What" className="h-8 w-full text-xs sm:w-[17rem]">
        <span className="text-muted-foreground shrink-0">What</span>
        <span className="min-w-0 flex-1 truncate text-left">
          <SelectValue />
        </span>
      </SelectTrigger>
      <SelectContent className="max-h-96">
        <SelectItem value={ALL}>Everything</SelectItem>
        {ACTION_GROUPS.map((group) => (
          <React.Fragment key={group.id}>
            <SelectSeparator />
            <SelectGroup aria-label={group.label}>
              <SelectItem value={`group:${group.id}`} className="font-medium">
                {group.label}
              </SelectItem>
              {group.actions.map((action) => (
                <SelectItem key={action} value={action} className="pl-5">
                  {ACTION_LABELS[action]}
                </SelectItem>
              ))}
            </SelectGroup>
          </React.Fragment>
        ))}
      </SelectContent>
    </Select>
  );
}

function RenewalsSwitch({
  checked,
  onChange,
}: {
  checked: boolean;
  onChange: (checked: boolean) => void;
}) {
  const id = React.useId();
  return (
    <span className="inline-flex items-center gap-2">
      <Checkbox id={id} checked={checked} onCheckedChange={(value) => onChange(value === true)} />
      <Label
        htmlFor={id}
        className="text-muted-foreground text-xs font-medium"
        title="A signed-in browser renews its sign-in about every 15 minutes, and each renewal is recorded. They are hidden so they do not bury what people did."
      >
        Show automatic sign-in renewals
      </Label>
    </span>
  );
}

/** From and to, as local days, both inclusive. The same control as Search's (M8). */
function AuditDateRange({
  state,
  onChange,
}: {
  state: AuditState;
  onChange: (change: Partial<AuditState>) => void;
}) {
  const fromId = React.useId();
  const toId = React.useId();
  const [problem, setProblem] = React.useState<string | null>(null);

  function change(which: 'from' | 'to', value: string) {
    if (value !== '' && !isIsoDate(value)) return;
    const next = { from: state.from, to: state.to, [which]: value === '' ? null : value };
    if (next.from && next.to && next.to < next.from) {
      setProblem('The range must end on or after the day it starts.');
      return;
    }
    setProblem(null);
    onChange(next);
  }

  return (
    <div role="group" aria-label="Recorded between" className="flex flex-wrap items-center gap-1.5">
      {/* Each label stays with its box when the row wraps on a phone. */}
      <span className="inline-flex items-center gap-1.5">
        <Label htmlFor={fromId} className="text-muted-foreground text-xs font-medium">
          From
        </Label>
        <Input
          id={fromId}
          type="date"
          key={`from-${state.from ?? ''}`}
          defaultValue={state.from ?? ''}
          onChange={(event) => change('from', event.target.value)}
          className="h-8 w-[9.5rem] text-xs"
        />
      </span>
      <span className="inline-flex items-center gap-1.5">
        <Label htmlFor={toId} className="text-muted-foreground text-xs font-medium">
          to
        </Label>
        <Input
          id={toId}
          type="date"
          key={`to-${state.to ?? ''}`}
          defaultValue={state.to ?? ''}
          min={state.from ?? undefined}
          onChange={(event) => change('to', event.target.value)}
          className="h-8 w-[9.5rem] text-xs"
        />
      </span>
      {problem ? (
        <p role="alert" className="text-destructive w-full text-xs">
          {problem}
        </p>
      ) : null}
    </div>
  );
}
