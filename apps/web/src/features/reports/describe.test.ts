import { describe, expect, it } from 'vitest';

import type { Report } from '@/types/api';

import {
  STATUS_LABEL,
  anyInFlight,
  daysBetween,
  describeDates,
  describeFile,
  formatBytes,
  isInFlight,
  personReportFor,
  reportSubtitle,
  reportTitle,
  unavailableReason,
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
