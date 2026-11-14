import { describe, expect, it } from 'vitest';

import {
  EMPTY_AUDIT,
  actionsOf,
  auditApiQuery,
  auditHref,
  isFiltered,
  readAuditState,
  renewalsChoosable,
  withChange,
  withoutFilters,
} from './params';
import { groupById } from './vocabulary';

const RITA = '0192f8c1-1111-7000-8000-000000000000';

function read(query: string) {
  return readAuditState(new URLSearchParams(query));
}

describe('reading the address', () => {
  it('reads every filter', () => {
    const state = read(
      `who=${RITA.toUpperCase()}&what=group:people&renewals=true&from=2026-11-01&to=2026-11-13&page=3&page_size=50`,
    );
    expect(state).toEqual({
      who: { kind: 'account', id: RITA },
      what: { kind: 'group', id: 'people' },
      renewals: true,
      from: '2026-11-01',
      to: '2026-11-13',
      page: 3,
      pageSize: 50,
    });
  });

  it('reads the two kinds of entry no account made, and one action', () => {
    expect(read('who=anonymous').who).toEqual({ kind: 'anonymous' });
    expect(read('who=system').who).toEqual({ kind: 'system' });
    expect(read('what=report.clear').what).toEqual({ kind: 'action', action: 'report.clear' });
  });

  it('drops what it does not know, rather than ask the API to refuse it', () => {
    const state = read('who=someone&what=group:spaceships&from=2026-02-30&page=-2&page_size=7');
    expect(state).toEqual(EMPTY_AUDIT);
    expect(read('what=person.explode').what).toBeNull();
  });

  it('keeps only the start of a range that ends before it', () => {
    const state = read('from=2026-11-13&to=2026-11-01');
    expect([state.from, state.to]).toEqual(['2026-11-13', null]);
  });
});

describe('writing the address', () => {
  it('leaves the defaults out', () => {
    expect(auditHref(EMPTY_AUDIT)).toBe('/settings/audit');
  });

  it('round-trips', () => {
    const query = `who=${RITA}&what=group%3Aaccess&renewals=true&from=2026-11-01&page=2`;
    expect(auditHref(read(query))).toBe(`/settings/audit?${query}`);
  });

  it('drops the renewals switch where it means nothing', () => {
    expect(auditHref(read('what=group:people&renewals=true'))).toBe(
      '/settings/audit?what=group%3Apeople',
    );
  });

  it('goes back to page one on any change but the page', () => {
    const state = read('page=4');
    expect(withChange(state, { what: { kind: 'group', id: 'notes' } }).page).toBe(1);
    expect(withChange(state, { page: 5 }).page).toBe(5);
  });

  it('clears every filter and keeps the page size', () => {
    const state = read('who=system&renewals=true&page_size=50&page=3');
    expect(isFiltered(state)).toBe(true);
    expect(withoutFilters(state)).toEqual({ ...EMPTY_AUDIT, pageSize: 50 });
    expect(isFiltered(withoutFilters(state))).toBe(false);
  });
});

describe('what the API is asked', () => {
  it('sends a group as its actions, and the account as `actor`', () => {
    const query = new URLSearchParams(
      auditApiQuery(read(`who=${RITA}&what=group:people`), 'Asia/Kolkata'),
    );
    expect(query.get('actor')).toBe(RITA);
    expect(query.getAll('action')).toEqual(['person.create', 'person.update', 'person.delete']);
    expect(query.get('tz')).toBe('Asia/Kolkata');
    expect([query.get('page'), query.get('page_size')]).toEqual(['1', '25']);
  });

  it('sends no account as `no_account`, and every action as none', () => {
    const query = new URLSearchParams(auditApiQuery(read('who=anonymous'), undefined));
    expect(query.get('no_account')).toBe('anonymous');
    expect(query.has('actor')).toBe(false);
    expect(query.getAll('action')).toEqual([]);
    expect(query.has('tz')).toBe(false);
  });

  it('asks for the renewals only where the switch means something', () => {
    expect(auditApiQuery(read('renewals=true'), undefined)).toContain('renewals=true');
    expect(auditApiQuery(read('what=group:access&renewals=true'), undefined)).toContain(
      'renewals=true',
    );
    expect(auditApiQuery(read('what=group:reports&renewals=true'), undefined)).not.toContain(
      'renewals',
    );
  });
});

describe('the renewals switch', () => {
  it('is offered for everything, and for a group with the renewals in it', () => {
    expect(renewalsChoosable(null)).toBe(true);
    expect(renewalsChoosable({ kind: 'group', id: 'access' })).toBe(true);
  });

  it('is not offered where it would change nothing', () => {
    expect(renewalsChoosable({ kind: 'group', id: 'people' })).toBe(false);
    expect(renewalsChoosable({ kind: 'action', action: 'auth.token_refreshed' })).toBe(false);
    expect(renewalsChoosable({ kind: 'action', action: 'auth.login' })).toBe(false);
  });

  it('a group stands for all of its actions', () => {
    expect(actionsOf({ kind: 'group', id: 'analysis' })).toEqual(groupById('analysis')?.actions);
    expect(actionsOf(null)).toEqual([]);
  });
});
