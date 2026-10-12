'use client';

import { type QueryClient, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { queryKeys } from '@/lib/query/keys';
import type { Report, ReportPage, ReportRequest } from '@/types/api';

import { POLL_INTERVAL_MS, anyInFlight, isInFlight, withoutReports } from './describe';
import type { ReportListParams } from './list';

/**
 * The API calls, loaded when one is first made (see `api.ts`): a page that
 * only shows settled reports never needs them.
 */
const api = () => import('./api');

/**
 * A page of reports, as the server rendered it, followed while anything on it
 * is still being made — and not a moment longer: a settled page asks nothing,
 * so an open Reports tab costs the API nothing (and Neon no wake-ups) once
 * every report on it is ready.
 */
export function useReportPage(params: ReportListParams, initial: ReportPage) {
  return useQuery({
    queryKey: queryKeys.reports.list(params.page, params.pageSize, params.everyone),
    queryFn: async ({ signal }) => (await api()).fetchReportPage(params, signal),
    initialData: initial,
    // The server's page is fresh when it arrives; asking again at once would
    // only repeat it.
    staleTime: POLL_INTERVAL_MS,
    refetchInterval: (query) => (anyInFlight(query.state.data?.items) ? POLL_INTERVAL_MS : false),
    refetchOnWindowFocus: (query) => anyInFlight(query.state.data?.items),
  });
}

/** One report, followed until it is ready, failed or withdrawn. */
export function useReport(reportId: string | null, initial?: Report) {
  return useQuery({
    queryKey: queryKeys.reports.detail(reportId ?? 'none'),
    queryFn: async ({ signal }) => (await api()).fetchReport(reportId as string, signal),
    enabled: reportId !== null,
    initialData: initial,
    refetchInterval: (query) =>
      query.state.data && isInFlight(query.state.data.status) ? POLL_INTERVAL_MS : false,
  });
}

/** Ask for a report; the list is refreshed so it shows the new row at once. */
export function useRequestReport() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({ body, idempotencyKey }: { body: ReportRequest; idempotencyKey: string }) =>
      (await api()).requestReport(body, idempotencyKey),
    onSuccess: ({ data }) => {
      client.setQueryData(queryKeys.reports.detail(data.id), data);
      void client.invalidateQueries({ queryKey: [...queryKeys.reports.all, 'list'] });
    },
  });
}

/**
 * After a deletion: drop the erased reports from every cached page at once, so
 * no row lingers while the pages are asked for again, then ask. Pages that are
 * not on screen (the dashboard's, when on Reports) are only marked stale and
 * refetch when next shown.
 */
function afterDeletion(client: QueryClient, gone: (report: Report) => boolean) {
  client.setQueriesData<ReportPage>({ queryKey: [...queryKeys.reports.all, 'list'] }, (page) =>
    page ? withoutReports(page, gone) : page,
  );
  return client.invalidateQueries({ queryKey: [...queryKeys.reports.all, 'list'] });
}

/** Erase one report (ADR-075). */
export function useDeleteReport() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (report: Pick<Report, 'id'>) => (await api()).deleteReport(report.id),
    onSuccess: async (_, report) => {
      client.removeQueries({ queryKey: queryKeys.reports.detail(report.id) });
      await afterDeletion(client, (cached) => cached.id === report.id);
    },
  });
}

/** Erase every one of the caller's own reports (ADR-075). */
export function useClearReports(viewerId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async () => (await api()).clearReports(),
    onSuccess: async () => {
      await afterDeletion(client, (cached) => cached.requested_by === viewerId);
    },
  });
}

export function useDownloadReport() {
  return useMutation({
    mutationFn: async (report: Pick<Report, 'id' | 'filename'>) =>
      (await api()).downloadReport(report),
  });
}
