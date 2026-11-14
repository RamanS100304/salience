import 'server-only';

import { readTimeZone } from '@/features/analytics/queries';
import { endpoints } from '@/lib/api/endpoints';
import { ApiError } from '@/lib/api/problem';
import { serverFetch } from '@/lib/api/server';
import type { AuditActors, AuditEntryPage } from '@/types/api';

import { type AuditState, auditApiQuery } from './params';

/**
 * Server-side reads for the audit page (ADR-082), as the search page reads
 * (M8): the filters write the address, and the server asks the API for that
 * view. The dates are days in the reader's zone, from the cookie
 * `TimeZoneSync` writes (ADR-059); a zone the API refuses is the cookie's
 * fault, and the view is drawn in the account's zone instead of failing.
 */
export async function listAuditEntries(state: AuditState): Promise<AuditEntryPage> {
  const path = endpoints.auditLogs.list();
  const zone = await readTimeZone();
  try {
    return await serverFetch<AuditEntryPage>(`${path}?${auditApiQuery(state, zone)}`);
  } catch (error) {
    if (
      zone &&
      error instanceof ApiError &&
      error.status === 422 &&
      error.code === 'INVALID_TIMEZONE'
    ) {
      return serverFetch<AuditEntryPage>(`${path}?${auditApiQuery(state, undefined)}`);
    }
    throw error;
  }
}

/** Whom the "who" filter offers. */
export function listAuditActors(): Promise<AuditActors> {
  return serverFetch<AuditActors>(endpoints.auditLogs.actors());
}
