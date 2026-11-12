import { defaultFilter } from 'cmdk';
import { describe, expect, it } from 'vitest';

import { NAV_SECTIONS } from '@/components/layout/nav-config';

import {
  ACTION_VALUES,
  conversationValue,
  messageValue,
  namesAPageOrAction,
  navValue,
  personValue,
  searchAllValue,
} from './palette';

const ID = '01a1170b-093d-7121-bffb-20844fde18c3';
/** cmdk's own ranking, the one the palette uses (it sets no `filter`). */
const score = (value: string, typed: string) => defaultFilter(value, typed);

const PAGES = NAV_SECTIONS.flatMap((section) => section.items);
const ALL = [...PAGES.map(navValue), ...Object.values(ACTION_VALUES)];
const pageValue = (label: string) => {
  const item = PAGES.find((i) => i.label === label);
  if (!item) throw new Error(label);
  return navValue(item);
};

function results(typed: string) {
  return [
    score(searchAllValue(typed), typed),
    score(personValue(typed, { id: ID, code: 'Demo B' }), typed),
    score(
      conversationValue(typed, { id: ID, title: 'Demo — Escalation', person_code: 'Demo B' }),
      typed,
    ),
    score(messageValue(typed, { message_id: ID, person_code: 'Demo B' }), typed),
  ];
}

describe('the palette ranks a named page or action above search', () => {
  it.each([
    ['sign out', 'sign out log out'],
    ['reports', pageValue('Reports')],
    ['search', pageValue('Search')],
    ['people', pageValue('People')],
  ])('Enter on "%s" runs it, not a search', (typed, value) => {
    const named = score(value, typed);
    for (const result of results(typed)) expect(named).toBeGreaterThan(result);
  });

  it('keeps every search entry, whatever was typed', () => {
    for (const typed of ['trap', 'xhaust', 'hopeless', 'demo b']) {
      for (const result of results(typed)) expect(result).toBeGreaterThan(0.5);
    }
  });

  it('puts a person whose code begins with the words first within their group', () => {
    const [all, person] = results('demo b');
    expect(person).toBeGreaterThan(all as number);
  });

  it('puts "Search messages for" above the results otherwise', () => {
    const [all, ...rest] = results('hopeless');
    for (const result of rest) expect(all).toBeGreaterThanOrEqual(result);
  });
});

describe('which comes first: pages and actions, or the search', () => {
  it.each(['sign out', 'reports', 'search', 'people', 'dashboard', 'theme', 'Sign Out'])(
    '"%s" names a page or action: they come first',
    (typed) => expect(namesAPageOrAction(typed, ALL)).toBe(true),
  );

  it.each(['hopeless', 'demo b', 'trap', 'xhaust', 'sleep badly', 'mentalbert x'])(
    '"%s" does not: the search comes first',
    (typed) => expect(namesAPageOrAction(typed, ALL)).toBe(false),
  );
});
