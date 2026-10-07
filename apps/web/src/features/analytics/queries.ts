import 'server-only';

import { cookies } from 'next/headers';

import { endpoints } from '@/lib/api/endpoints';
import { ApiError } from '@/lib/api/problem';
import { serverFetch } from '@/lib/api/server';
import { TIME_ZONE_COOKIE, isPlausibleZone } from '@/lib/time-zone';
import type {
  AnalyticsOverview,
  Granularity,
  PersonAnalytics,
  SessionAnalytics,
} from '@/types/api';

import { type RangeSelection, rangeDates, readGranularity, readRange, todayIn } from './range';

/**
 * Server-side reads for the analytics pages (M6).
 *
 * Each page makes one analytics request, and it is started before the page
 * awaits anything else (`eager`, M3b §8.6): on Neon a request is a few round
 * trips, and a page that waited for the user first would pay for both in turn.
 * That is why the zone comes from the cookie rather than from the user's
 * settings — the cookie is already in the request.
 */

export interface AnalyticsRequest {
  selection: RangeSelection;
  from: string;
  to: string;
  granularity?: Granularity;
  /** The browser's zone, when it has told us; otherwise the API uses the account's. */
  timeZone?: string;
}

/** The reader's zone from the cookie `TimeZoneSync` writes, if it is there and well formed. */
export async function readTimeZone(): Promise<string | undefined> {
  const value = (await cookies()).get(TIME_ZONE_COOKIE)?.value;
  return isPlausibleZone(value) ? value : undefined;
}

/**
 * What the address asks for, in dates.
 *
 * A preset ends on today in the reader's zone. Without the cookie — the first
 * page on a new device — "today" is taken in UTC and the server draws the days
 * in the account's zone, so the range may be a day off for that one page; the
 * browser then writes the cookie and refreshes it (`TimeZoneSync`).
 */
export async function readAnalyticsRequest(params: URLSearchParams): Promise<AnalyticsRequest> {
  const timeZone = await readTimeZone();
  const selection = readRange(params);
  const { from, to } = rangeDates(selection, todayIn(timeZone ?? 'UTC'));
  return { selection, from, to, granularity: readGranularity(params), timeZone };
}

function query(request: AnalyticsRequest, withZone: boolean): string {
  const params = new URLSearchParams({ from: request.from, to: request.to });
  if (request.granularity) params.set('granularity', request.granularity);
  if (withZone && request.timeZone) params.set('tz', request.timeZone);
  return params.toString();
}

/**
 * Fetch with the browser's zone, and without it if the API does not know it.
 *
 * A zone the API refuses (`INVALID_TIMEZONE`) is the cookie's fault, not the
 * reader's: the page is drawn in the account's zone instead of failing. Every
 * other error, including a range the API refuses, reaches the page.
 */
async function withZoneFallback<T>(path: string, request: AnalyticsRequest): Promise<T> {
  try {
    return await serverFetch<T>(`${path}?${query(request, true)}`);
  } catch (error) {
    if (
      request.timeZone &&
      error instanceof ApiError &&
      error.status === 422 &&
      error.code === 'INVALID_TIMEZONE'
    ) {
      return serverFetch<T>(`${path}?${query(request, false)}`);
    }
    throw error;
  }
}

export function getOverview(request: AnalyticsRequest): Promise<AnalyticsOverview> {
  return withZoneFallback(endpoints.analytics.overview(), request);
}

export function getPersonAnalytics(
  personId: string,
  request: AnalyticsRequest,
): Promise<PersonAnalytics> {
  return withZoneFallback(endpoints.analytics.person(personId), request);
}

/** One conversation, whole: no range applies, so no zone either. */
export function getSessionAnalytics(sessionId: string): Promise<SessionAnalytics> {
  return serverFetch<SessionAnalytics>(endpoints.analytics.session(sessionId));
}

/** A range the API refused, as the page should explain it, or null for any other error. */
export function rangeProblem(error: unknown): string | null {
  if (!(error instanceof ApiError) || error.status !== 422) return null;
  if (error.code === 'DATE_RANGE_TOO_LONG' || error.code === 'INVALID_DATE_RANGE') {
    return error.detailOrMessage;
  }
  return null;
}
