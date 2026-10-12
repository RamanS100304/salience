import { describe, expect, it } from 'vitest';

import type { Report, ReportPage } from '@/types/api';

import {
  STATUS_LABEL,
  anyInFlight,
  canDeleteReport,
  countReports,
  daysBetween,
  deletionWarning,
  describeDates,
  describeFile,
  formatBytes,
  isInFlight,
  pageAfterDeletion,
  personReportFor,
  reportSubtitle,
  reportTitle,
  unavailableReason,
  withoutReports,
} from './describe';

function report(overrides: Partial<Report> = {}): Report {
  return {
    id: '01a12c4d-5591-7351-8e2a-85098498c583',
    scope: 'SESSION',
    status: 'READY',
    person_id: 'p',
    person_code: 'Demo B',
    session_id: 's',
    session_title: 'Late-night call',
    timezone: 'Asia/Kolkata',
    range_start: null,
    range_end: null,
    granularity: null,
    requested_by: 'u',
    requested_by_name: 'Rita Researcher',
    created_at: '2026-10-11T18:50:00Z',
    started_at: '2026-10-11T18:50:01Z',
    generated_at: '2026-10-11T18:50:02Z',
    failed_at: null,
    withdrawn_at: null,
    file_size_bytes: 111_431,
    page_count: 3,
    error_code: null,
    failure: null,
    downloadable: true,
    filename: 'salience-conversation-demo-b-late-night-call-2026-10-12.pdf',
    ...overrides,
  };
}

describe('the lifecycle', () => {
  it('follows only a report the server is still making', () => {
    expect(isInFlight('PENDING')).toBe(true);
    expect(isInFlight('GENERATING')).toBe(true);
    for (const settled of ['READY', 'FAILED', 'WITHDRAWN'] as const) {
      expect(isInFlight(settled)).toBe(false);
    }
  });

  it('follows a page while anything on it is in flight', () => {
    expect(anyInFlight(undefined)).toBe(false);
    expect(anyInFlight([report(), report({ status: 'FAILED' })])).toBe(false);
    expect(anyInFlight([report(), report({ status: 'GENERATING' })])).toBe(true);
  });

  it('names every status in words', () => {
    expect(Object.values(STATUS_LABEL)).toEqual([
      'Queued',
      'Being made',
      'Ready',
      'Failed',
      'Withdrawn',
    ]);
  });

  it('says why a report cannot be downloaded', () => {
    expect(unavailableReason(report())).toBeNull();
    expect(unavailableReason(report({ status: 'WITHDRAWN' }))).toMatch(/deleted/);
    expect(
      unavailableReason(report({ status: 'FAILED', failure: 'It took too long to make.' })),
    ).toBe('It took too long to make.');
    expect(unavailableReason(report({ status: 'FAILED' }))).toMatch(/Ask for it again/);
  });
});

describe('naming a report', () => {
  it('names a conversation report by its title and person', () => {
    expect(reportTitle(report())).toBe('Late-night call');
    expect(reportSubtitle(report())).toBe('Conversation · Demo B');
  });

  it('names a person report by the person and its dates', () => {
    const person = report({
      scope: 'PERSON',
      session_id: null,
      session_title: null,
      range_start: '2026-07-14',
      range_end: '2026-10-11',
      granularity: 'week',
    });
    expect(reportTitle(person)).toBe('Demo B');
    expect(reportSubtitle(person)).toBe('Person · 14 Jul – 11 Oct 2026 · 90 days');
  });

  it('writes the year twice only when the range crosses one', () => {
    expect(describeDates('2025-12-28', '2026-01-03')).toBe('28 Dec 2025 – 3 Jan 2026');
    expect(describeDates('2026-10-11', '2026-10-11')).toBe('11 Oct 2026');
  });

  it('counts days inclusively', () => {
    expect(daysBetween('2026-07-14', '2026-10-11')).toBe(90);
    expect(daysBetween('2026-10-11', '2026-10-11')).toBe(1);
  });

  it('describes the file once there is one', () => {
    expect(describeFile(report())).toBe('3 pages · 109 KB');
    expect(describeFile(report({ page_count: 1, file_size_bytes: 900 }))).toBe('1 page · 900 B');
    expect(describeFile(report({ page_count: null, file_size_bytes: null }))).toBeNull();
    expect(formatBytes(3 * 1024 * 1024)).toBe('3.0 MB');
  });
});

describe('asking for a person report', () => {
  it('sends the dates it showed, ending today in the reader’s zone', () => {
    // 20:00 UTC on 11 Oct is already 12 Oct in India.
    const now = new Date('2026-10-11T20:00:00Z');
    expect(personReportFor('p', '90d', 'Asia/Kolkata', now)).toEqual({
      scope: 'PERSON',
      person_id: 'p',
      start_date: '2026-07-15',
      end_date: '2026-10-12',
      timezone: 'Asia/Kolkata',
    });
    expect(personReportFor('p', '30d', 'UTC', now).start_date).toBe('2026-09-12');
    expect(personReportFor('p', '1y', 'UTC', now).start_date).toBe('2025-10-12');
  });
});

function pageOf(items: Report[], meta: Partial<ReportPage['meta']> = {}): ReportPage {
  return {
    items,
    meta: {
      page: 1,
      page_size: 25,
      total_items: items.length,
      total_pages: 1,
      has_next: false,
      has_previous: false,
      ...meta,
    },
  };
}

describe('deleting a report (ADR-075)', () => {
  it('is offered on the reader’s own reports, and on anyone’s to an Admin', () => {
    const ritas = report({ requested_by: 'rita' });
    expect(canDeleteReport(ritas, 'rita', false)).toBe(true);
    expect(canDeleteReport(ritas, 'sam', false)).toBe(false);
    expect(canDeleteReport(ritas, 'ada', true)).toBe(true);
  });

  it('says what is lost, and whose it was', () => {
    const ritas = report({ requested_by: 'rita', requested_by_name: 'Rita Researcher' });
    const own = deletionWarning(ritas, 'rita');
    expect(own).toMatch(/erased for good/);
    expect(own).not.toMatch(/Rita/);
    expect(deletionWarning(ritas, 'ada')).toMatch(/Rita Researcher’s report/);
    expect(deletionWarning({ ...ritas, status: 'GENERATING' }, 'rita')).toMatch(/making it stops/);
    expect(deletionWarning(ritas, 'rita')).not.toMatch(/%/);
  });

  it('counts in words a person would say', () => {
    expect(countReports(1)).toBe('1 report');
    expect(countReports(3)).toBe('3 reports');
    expect(countReports(0)).toBe('0 reports');
  });

  it('takes the erased rows out of a cached page, and its counts with them', () => {
    const a = report({ id: 'a', requested_by: 'rita' });
    const b = report({ id: 'b', requested_by: 'ravi' });
    const page = pageOf([a, b], {
      page: 1,
      page_size: 2,
      total_items: 3,
      total_pages: 2,
      has_next: true,
    });

    const after = withoutReports(page, (r) => r.id === 'a');
    expect(after.items.map((r) => r.id)).toEqual(['b']);
    expect(after.meta).toMatchObject({ total_items: 2, total_pages: 1, has_next: false });

    // Nothing erased on this page: the same object, so React Query sees no change.
    expect(withoutReports(page, () => false)).toBe(page);
    // Clearing the reader's own leaves everyone else's.
    expect(withoutReports(page, (r) => r.requested_by === 'rita').items).toEqual([b]);
  });

  it('moves back to the last page that still has rows when one is emptied', () => {
    const emptied = pageOf([], { page: 3, page_size: 10, total_items: 20, total_pages: 2 });
    expect(pageAfterDeletion(emptied, 3)).toBe(2);
    // Everything gone: page 1, whose empty state is the honest one.
    expect(pageAfterDeletion(pageOf([], { page: 2, total_items: 0, total_pages: 0 }), 2)).toBe(1);
    // A page with rows, or the first page, stays where it is.
    expect(pageAfterDeletion(pageOf([report()]), 2)).toBeNull();
    expect(pageAfterDeletion(pageOf([]), 1)).toBeNull();
  });
});
