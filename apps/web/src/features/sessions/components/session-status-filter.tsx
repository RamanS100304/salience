'use client';

import { usePathname, useRouter, useSearchParams } from 'next/navigation';
import * as React from 'react';

import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { filterPatch } from '@/lib/table/search-params';
import { patchQuery } from '@/lib/table/state';

import {
  ALL_STATUSES,
  SESSION_STATUSES,
  SESSION_STATUS_LABELS,
  SESSION_STATUS_PARAM,
  toSessionStatusFilter,
} from '../schemas';

/**
 * Narrow a subject's conversations to one lifecycle state.
 *
 * URL-synced like every other view control, so "the closed conversations for
 * Person A" is a link. Changing the filter returns to page one — staying on
 * page four of a list that now has one page shows an empty table and looks like
 * a failure.
 */
export function SessionStatusFilter() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const [, startTransition] = React.useTransition();

  const current = toSessionStatusFilter(searchParams.get(SESSION_STATUS_PARAM));

  function apply(value: string) {
    const query = patchQuery(
      searchParams,
      filterPatch(SESSION_STATUS_PARAM, value === ALL_STATUSES ? null : value),
    );
    startTransition(() => {
      router.replace(query ? `${pathname}?${query}` : pathname, { scroll: false });
    });
  }

  return (
    <Select value={current ?? ALL_STATUSES} onValueChange={apply}>
      <SelectTrigger className="w-44" aria-label="Filter by status">
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        <SelectItem value={ALL_STATUSES}>All statuses</SelectItem>
        {SESSION_STATUSES.map((status) => (
          <SelectItem key={status} value={status}>
            {SESSION_STATUS_LABELS[status]}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}
