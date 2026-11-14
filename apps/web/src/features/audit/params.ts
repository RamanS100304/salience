import { type SearchParamsLike, isIsoDate } from '@/features/search/params';
import { DEFAULT_PAGE_SIZE, PAGE_SIZE_OPTIONS } from '@/lib/table/state';
import type { AuditActionName, AuditNoAccount } from '@/types/api';

import { type ActionGroupId, RENEWAL, groupById, isAction } from './vocabulary';

/**
 * The audit page's state, and the address it lives in (ADR-082).
 *
 * Like every list in the app the view is in the query string, so a view of
 * the trail is a link: `who` (an account's id, `anonymous` or `system`),
 * `what` (`group:<id>` or one action), `renewals`, `from`, `to`, `page`,
 * `page_size`. Every value is validated on the way in: an unknown one is
 * dropped, never sent to the API to be refused.
 */

export const AUDIT_PARAM = {
  who: 'who',
  what: 'what',
  renewals: 'renewals',
  from: 'from',
  to: 'to',
  page: 'page',
  pageSize: 'page_size',
} as const;

export type AuditWho = { kind: 'account'; id: string } | { kind: AuditNoAccount };

export type AuditWhat =
  { kind: 'group'; id: ActionGroupId } | { kind: 'action'; action: AuditActionName };

export interface AuditState {
  who: AuditWho | null;
  what: AuditWhat | null;
  renewals: boolean;
  from: string | null;
  to: string | null;
  page: number;
  pageSize: number;
}

export const EMPTY_AUDIT: AuditState = {
  who: null,
  what: null,
  renewals: false,
  from: null,
  to: null,
  page: 1,
  pageSize: DEFAULT_PAGE_SIZE,
};

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const GROUP_PREFIX = 'group:';

function positiveInt(value: string | null, fallback: number): number {
  const parsed = Number.parseInt(value ?? '', 10);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : fallback;
}

export function parseWho(value: string | null): AuditWho | null {
  if (value === 'anonymous' || value === 'system') return { kind: value };
  if (value !== null && UUID.test(value)) return { kind: 'account', id: value.toLowerCase() };
  return null;
}

export function whoValue(who: AuditWho): string {
  return who.kind === 'account' ? who.id : who.kind;
}

export function parseWhat(value: string | null): AuditWhat | null {
  if (value === null) return null;
  if (value.startsWith(GROUP_PREFIX)) {
    const group = groupById(value.slice(GROUP_PREFIX.length));
    return group ? { kind: 'group', id: group.id } : null;
  }
  return isAction(value) ? { kind: 'action', action: value } : null;
}

export function whatValue(what: AuditWhat): string {
  return what.kind === 'group' ? `${GROUP_PREFIX}${what.id}` : what.action;
}

/** The actions a "What" choice stands for; empty for every action. */
export function actionsOf(what: AuditWhat | null): readonly AuditActionName[] {
  if (what === null) return [];
  if (what.kind === 'action') return [what.action];
  return groupById(what.id)?.actions ?? [];
}

/** Whether the renewals switch means anything: not when renewals are all that is asked for. */
export function renewalsChoosable(what: AuditWhat | null): boolean {
  const actions = actionsOf(what);
  return actions.length === 0 || (actions.includes(RENEWAL) && actions.length > 1);
}

export function readAuditState(params: SearchParamsLike): AuditState {
  const pageSize = positiveInt(params.get(AUDIT_PARAM.pageSize), DEFAULT_PAGE_SIZE);
  const from = params.get(AUDIT_PARAM.from);
  const to = params.get(AUDIT_PARAM.to);
  const validFrom = isIsoDate(from) ? from : null;
  const validTo = isIsoDate(to) ? to : null;
  return {
    who: parseWho(params.get(AUDIT_PARAM.who)),
    what: parseWhat(params.get(AUDIT_PARAM.what)),
    renewals: params.get(AUDIT_PARAM.renewals) === 'true',
    from: validFrom,
    // A range that ends before it starts keeps its start only.
    to: validTo && (!validFrom || validTo >= validFrom) ? validTo : null,
    page: positiveInt(params.get(AUDIT_PARAM.page), 1),
    pageSize: PAGE_SIZE_OPTIONS.includes(pageSize) ? pageSize : DEFAULT_PAGE_SIZE,
  };
}

/** Whether anything narrows the trail: what "Clear filters" would clear. */
export function isFiltered(state: AuditState): boolean {
  return (
    state.who !== null ||
    state.what !== null ||
    state.renewals ||
    state.from !== null ||
    state.to !== null
  );
}

/** The query string for a state, defaults left out, so one view has one address. */
export function auditQuery(state: AuditState): string {
  const params = new URLSearchParams();
  if (state.who) params.set(AUDIT_PARAM.who, whoValue(state.who));
  if (state.what) params.set(AUDIT_PARAM.what, whatValue(state.what));
  if (state.renewals && renewalsChoosable(state.what)) params.set(AUDIT_PARAM.renewals, 'true');
  if (state.from) params.set(AUDIT_PARAM.from, state.from);
  if (state.to) params.set(AUDIT_PARAM.to, state.to);
  if (state.page > 1) params.set(AUDIT_PARAM.page, String(state.page));
  if (state.pageSize !== DEFAULT_PAGE_SIZE)
    params.set(AUDIT_PARAM.pageSize, String(state.pageSize));
  return params.toString();
}

export function auditHref(state: AuditState): string {
  const query = auditQuery(state);
  return query ? `/settings/audit?${query}` : '/settings/audit';
}

/** A change to the view. Any change but the page goes back to page one. */
export function withChange(state: AuditState, change: Partial<AuditState>): AuditState {
  return { ...state, ...change, page: change.page ?? 1 };
}

/** Every filter cleared; the page size is kept. */
export function withoutFilters(state: AuditState): AuditState {
  return { ...EMPTY_AUDIT, pageSize: state.pageSize };
}

/** The API's query for a state, with the reader's zone for the dates (ADR-055). */
export function auditApiQuery(state: AuditState, timeZone: string | undefined): string {
  const params = new URLSearchParams();
  if (state.who?.kind === 'account') params.set('actor', state.who.id);
  else if (state.who) params.set('no_account', state.who.kind);
  for (const action of actionsOf(state.what)) params.append('action', action);
  if (state.renewals && renewalsChoosable(state.what)) params.set('renewals', 'true');
  if (state.from) params.set('from', state.from);
  if (state.to) params.set('to', state.to);
  params.set('page', String(state.page));
  params.set('page_size', String(state.pageSize));
  if (timeZone) params.set('tz', timeZone);
  return params.toString();
}
