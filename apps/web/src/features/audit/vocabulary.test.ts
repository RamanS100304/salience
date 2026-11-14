import { describe, expect, it } from 'vitest';

import {
  ACTION_GROUPS,
  ACTION_LABELS,
  ALL_ACTIONS,
  RENEWAL,
  groupById,
  isAction,
} from './vocabulary';

describe('the audit vocabulary', () => {
  it('puts every action in exactly one group', () => {
    const grouped = ACTION_GROUPS.flatMap((group) => group.actions);
    expect([...grouped].sort()).toEqual([...ALL_ACTIONS].sort());
    expect(new Set(grouped).size).toBe(grouped.length);
  });

  it('words every action, each differently', () => {
    const labels = Object.values(ACTION_LABELS);
    expect(labels.every((label) => label.trim().length > 0)).toBe(true);
    expect(new Set(labels).size).toBe(labels.length);
  });

  it('keeps the renewals with sign-in', () => {
    expect(groupById('access')?.actions).toContain(RENEWAL);
  });

  it('knows an action from anything else', () => {
    expect(isAction('person.create')).toBe(true);
    expect(isAction('person.explode')).toBe(false);
    expect(isAction('toString')).toBe(false);
  });
});
