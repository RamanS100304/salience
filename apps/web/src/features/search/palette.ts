import { defaultFilter } from 'cmdk';

import type { NavItem } from '@/components/layout/nav-config';

/**
 * The `value`s the command palette gives its search entries (M8, ADR-076).
 *
 * cmdk filters and ranks every entry by its `value` against what was typed. A
 * search result must never be filtered out — the API has already decided it
 * matches, by stem or inside a word — so each value contains the typed words.
 * But a value that *begins* with them scores 0.99, as high as a page or action
 * whose name is what was typed, and the first entry is what Enter runs: typing
 * "sign out" and pressing Enter searched for "sign out" (found rehearsing on
 * Raman's app, module record §2). So the typed words come after a fixed
 * lead-in, where cmdk scores them 0.9: below a page or action named exactly
 * that, above a fuzzy match on a page's keywords. A person whose code begins
 * with the words leads, as a direct hit should.
 *
 * cmdk sorts the entries within a group by those scores, but in the palette
 * it did not reorder the groups, and Enter runs the first entry on screen. So
 * the palette also orders the groups itself: when what was typed names a page
 * or an action (`namesAPageOrAction`), those come first; otherwise the search
 * entries do, "Search messages for …" at their head.
 *
 * `palette.test.ts` holds both with cmdk's own scorer.
 */

/** cmdk's score for a value that begins with what was typed. */
export const NAMED_SCORE = 0.95;

/** The palette's actions, by the value cmdk matches them on. */
export const ACTION_VALUES = {
  account: 'account profile sessions',
  theme: 'theme dark light appearance',
  sidebar: 'sidebar collapse expand',
  copyLink: 'copy link share url',
  signOut: 'sign out log out',
} as const;

/** A page's value: its label, its line and its keywords. */
export function navValue(item: Pick<NavItem, 'label' | 'description' | 'keywords'>): string {
  return `${item.label} ${item.description} ${(item.keywords ?? []).join(' ')}`;
}

/** Whether `typed` names one of these values outright, rather than matching it loosely. */
export function namesAPageOrAction(typed: string, values: readonly string[]): boolean {
  return values.some((value) => defaultFilter(value, typed) >= NAMED_SCORE);
}

export function searchAllValue(typed: string): string {
  return `messages containing ${typed}`;
}

export function personValue(typed: string, person: { id: string; code: string }): string {
  return `${person.code} ${typed} person ${person.id}`;
}

export function conversationValue(
  typed: string,
  conversation: { id: string; title: string; person_code: string },
): string {
  return `${conversation.title} ${conversation.person_code} conversation ${typed} ${conversation.id}`;
}

export function messageValue(
  typed: string,
  hit: { message_id: string; person_code: string },
): string {
  return `message in ${hit.person_code} ${typed} ${hit.message_id}`;
}
