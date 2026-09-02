'use client';

import {
  ArrowDown,
  ArrowUp,
  ChevronLeft,
  ChevronRight,
  ChevronsUpDown,
  Settings2,
} from 'lucide-react';
import Link from 'next/link';
import { usePathname, useRouter, useSearchParams } from 'next/navigation';
import * as React from 'react';

import { EmptyState } from '@/components/shared/empty-state';
import { ErrorState } from '@/components/shared/error-state';
import { SkeletonTable } from '@/components/shared/skeletons';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import {
  DEFAULT_PAGE_SIZE,
  nextSortState,
  pagePatch,
  pageRange,
  patchQuery,
  readTableState,
  sortPatch,
} from '@/lib/table/state';
import type { SortState } from '@/types/domain';
import { cn } from '@/lib/utils';

/**
 * The product's table.
 *
 * Three decisions define it, and they are the ones that make every later module
 * cheaper:
 *
 * **1. State lives in the URL, not in the component.** Sort and page are query
 * parameters (see `lib/table/state`), so a view is a link, the back button
 * behaves, and the same parameters are what gets sent to the API. The table
 * never sorts or slices rows itself — it renders the page it was given and
 * writes the request for the next one. That is what lets it sit in front of
 * server-side pagination without a rewrite.
 *
 * **2. Every state is a first-class prop.** Loading, error, empty and populated
 * are all rendered here (frontend invariant 3), so a page cannot ship three of
 * the four by accident.
 *
 * **3. Columns are data, not markup.** A column is an object with an id, a
 * header and a cell renderer, which is what makes column visibility, sorting
 * and the sticky header generic rather than per-table.
 */

export interface DataTableColumn<TRow> {
  /** Stable identifier; also the key for column-visibility state. */
  id: string;
  header: string;
  cell: (row: TRow) => React.ReactNode;
  /**
   * The field name the API sorts by. Omit to make the column unsortable —
   * which is the correct choice for a computed or composite cell.
   */
  sortKey?: string;
  align?: 'left' | 'right';
  /** Tailwind width class, e.g. `w-40`. */
  width?: string;
  /** Exclude from the column-visibility menu (identity and action columns). */
  pinned?: boolean;
  /** Present in the menu but off until switched on. */
  defaultHidden?: boolean;
  /** Render the header for screen readers only, e.g. an actions column. */
  srOnlyHeader?: boolean;
  cellClassName?: string;
}

export interface DataTableProps<TRow> {
  columns: DataTableColumn<TRow>[];
  rows: TRow[];
  rowKey: (row: TRow) => string;
  /** Describes the table to a screen reader. Required — it is the table's name. */
  caption: string;

  isLoading?: boolean;
  error?: unknown;
  /** Shown when there are no rows and nothing failed. */
  empty?: React.ReactNode;
  /** A control offered alongside the error message, usually "Try again". */
  errorAction?: React.ReactNode;

  /**
   * Total rows across every page, from the API's pagination metadata. Omit for
   * a table that already holds everything it will ever show.
   */
  total?: number;
  defaultPageSize?: number;
  defaultSort?: SortState | null;

  /** Makes each row a link. Preferred over an onClick — it is keyboard reachable. */
  rowHref?: (row: TRow) => string;

  selection?: {
    selectedIds: readonly string[];
    onChange: (ids: string[]) => void;
    /** Label for the select-all control. */
    label?: string;
  };

  /** Offer the column-visibility menu. On by default when any column is hideable. */
  columnVisibility?: boolean;
  /** Controls rendered above the table, on the left of the toolbar. */
  toolbar?: React.ReactNode;
  className?: string;
}

export function DataTable<TRow>({
  columns,
  rows,
  rowKey,
  caption,
  isLoading = false,
  error,
  empty,
  errorAction,
  total,
  defaultPageSize = DEFAULT_PAGE_SIZE,
  defaultSort = null,
  rowHref,
  selection,
  columnVisibility = true,
  toolbar,
  className,
}: DataTableProps<TRow>) {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();

  const state = readTableState(searchParams, { pageSize: defaultPageSize, sort: defaultSort });
  const range = pageRange(state, total ?? rows.length);

  const [hidden, setHidden] = React.useState<ReadonlySet<string>>(
    () => new Set(columns.filter((column) => column.defaultHidden).map((column) => column.id)),
  );

  const visibleColumns = columns.filter((column) => !hidden.has(column.id));
  const hideableColumns = columns.filter((column) => !column.pinned);
  const showVisibilityMenu = columnVisibility && hideableColumns.length > 0;

  const navigate = React.useCallback(
    (patch: Parameters<typeof patchQuery>[1]) => {
      const query = patchQuery(searchParams, patch);
      // `replace` rather than `push`: sorting a table is a refinement of the
      // current view, and pushing would make the back button walk through every
      // click instead of leaving the page.
      router.replace(query ? `${pathname}?${query}` : pathname, { scroll: false });
    },
    [pathname, router, searchParams],
  );

  const selectedIds = React.useMemo(
    () => new Set(selection?.selectedIds ?? []),
    [selection?.selectedIds],
  );
  const pageIds = rows.map(rowKey);
  const allOnPageSelected = pageIds.length > 0 && pageIds.every((id) => selectedIds.has(id));
  const someOnPageSelected = pageIds.some((id) => selectedIds.has(id));

  function toggleAllOnPage(checked: boolean) {
    if (!selection) return;
    const next = new Set(selectedIds);
    for (const id of pageIds) {
      if (checked) next.add(id);
      else next.delete(id);
    }
    selection.onChange([...next]);
  }

  function toggleRow(id: string, checked: boolean) {
    if (!selection) return;
    const next = new Set(selectedIds);
    if (checked) next.add(id);
    else next.delete(id);
    selection.onChange([...next]);
  }

  const columnCount = visibleColumns.length + (selection ? 1 : 0);

  return (
    <div className={cn('space-y-3', className)}>
      {(toolbar || showVisibilityMenu) && (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">{toolbar}</div>

          {showVisibilityMenu ? (
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button variant="outline" size="sm">
                  <Settings2 aria-hidden />
                  Columns
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                <DropdownMenuLabel>Visible columns</DropdownMenuLabel>
                <DropdownMenuSeparator />
                {hideableColumns.map((column) => (
                  <DropdownMenuCheckboxItem
                    key={column.id}
                    checked={!hidden.has(column.id)}
                    onCheckedChange={(checked) =>
                      setHidden((current) => {
                        const next = new Set(current);
                        if (checked) next.delete(column.id);
                        else next.add(column.id);
                        return next;
                      })
                    }
                    // Radix closes the menu on select; keeping it open lets the
                    // user toggle several columns without reopening it.
                    onSelect={(event) => event.preventDefault()}
                  >
                    {column.header}
                  </DropdownMenuCheckboxItem>
                ))}
              </DropdownMenuContent>
            </DropdownMenu>
          ) : null}
        </div>
      )}

      {isLoading ? (
        <SkeletonTable rows={Math.min(state.pageSize, 6)} columns={Math.max(columnCount, 2)} />
      ) : error ? (
        <ErrorState title="This table could not be loaded" error={error} action={errorAction} />
      ) : rows.length === 0 ? (
        (empty ?? <EmptyState title="Nothing here yet" description="No records match this view." />)
      ) : (
        <div className="border-border overflow-hidden rounded-xl border">
          <div className="overflow-x-auto">
            <table className="w-full caption-bottom text-sm">
              <caption className="sr-only">{caption}</caption>

              <thead className="glass sticky top-0 z-10">
                <tr className="border-border border-b">
                  {selection ? (
                    <th scope="col" className="w-10 px-4 py-3">
                      <Checkbox
                        checked={
                          allOnPageSelected ? true : someOnPageSelected ? 'indeterminate' : false
                        }
                        onCheckedChange={(checked) => toggleAllOnPage(checked === true)}
                        aria-label={selection.label ?? 'Select all rows on this page'}
                      />
                    </th>
                  ) : null}

                  {visibleColumns.map((column) => {
                    const isSorted = state.sort?.field === column.sortKey;
                    const SortIcon = !isSorted
                      ? ChevronsUpDown
                      : state.sort?.direction === 'asc'
                        ? ArrowUp
                        : ArrowDown;

                    return (
                      <th
                        key={column.id}
                        scope="col"
                        aria-sort={
                          isSorted
                            ? state.sort?.direction === 'asc'
                              ? 'ascending'
                              : 'descending'
                            : undefined
                        }
                        className={cn(
                          'text-muted-foreground px-4 py-3 text-xs font-medium uppercase tracking-wider',
                          column.align === 'right' ? 'text-right' : 'text-left',
                          column.width,
                        )}
                      >
                        {column.srOnlyHeader ? (
                          <span className="sr-only">{column.header}</span>
                        ) : column.sortKey ? (
                          <button
                            type="button"
                            onClick={() =>
                              navigate(sortPatch(nextSortState(state.sort, column.sortKey ?? '')))
                            }
                            className={cn(
                              'hover:text-foreground focus-visible:ring-ring/40 -mx-1 inline-flex items-center gap-1.5 rounded px-1 py-0.5 uppercase tracking-wider transition-colors focus-visible:outline-none focus-visible:ring-2',
                              isSorted && 'text-foreground',
                            )}
                          >
                            {column.header}
                            <SortIcon className="size-3.5" aria-hidden />
                          </button>
                        ) : (
                          column.header
                        )}
                      </th>
                    );
                  })}
                </tr>
              </thead>

              <tbody>
                {rows.map((row) => {
                  const id = rowKey(row);
                  const href = rowHref?.(row);

                  return (
                    <tr
                      key={id}
                      data-selected={selectedIds.has(id) || undefined}
                      className="border-border hover:bg-accent/40 data-[selected]:bg-primary/5 border-t transition-colors"
                    >
                      {selection ? (
                        <td className="px-4 py-3">
                          <Checkbox
                            checked={selectedIds.has(id)}
                            onCheckedChange={(checked) => toggleRow(id, checked === true)}
                            aria-label={`Select row ${id}`}
                          />
                        </td>
                      ) : null}

                      {visibleColumns.map((column, index) => (
                        <td
                          key={column.id}
                          className={cn(
                            'px-4 py-3 align-middle',
                            column.align === 'right' && 'text-right',
                            column.cellClassName,
                          )}
                        >
                          {/* The link wraps the first cell rather than the row:
                              a nested interactive element inside an anchor is
                              invalid HTML and breaks keyboard navigation. */}
                          {href && index === 0 ? (
                            <Link
                              href={href}
                              className="hover:text-primary focus-visible:ring-ring/40 rounded font-medium transition-colors focus-visible:outline-none focus-visible:ring-2"
                            >
                              {column.cell(row)}
                            </Link>
                          ) : (
                            column.cell(row)
                          )}
                        </td>
                      ))}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {total !== undefined && range.pageCount > 1 ? (
            <div className="border-border bg-surface/40 flex flex-wrap items-center justify-between gap-3 border-t px-4 py-3">
              <p className="text-muted-foreground text-xs" aria-live="polite">
                Showing {range.from}–{range.to} of {range.total}
              </p>

              <div className="flex items-center gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  disabled={!range.hasPrevious}
                  onClick={() => navigate(pagePatch(state.page - 1))}
                >
                  <ChevronLeft aria-hidden />
                  Previous
                </Button>
                <span className="text-muted-foreground px-1 text-xs tabular-nums">
                  {Math.min(state.page, range.pageCount)} / {range.pageCount}
                </span>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={!range.hasNext}
                  onClick={() => navigate(pagePatch(state.page + 1))}
                >
                  Next
                  <ChevronRight aria-hidden />
                </Button>
              </div>
            </div>
          ) : null}
        </div>
      )}
    </div>
  );
}
