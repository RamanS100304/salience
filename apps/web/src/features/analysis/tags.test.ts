import { describe, expect, it } from 'vitest';

import { MAX_TAGS_PER_TURN } from './schemas';
import { TAG_STYLES, groupTags, ownTagIds, toggleOwnTag, toggleTag } from './tags';
import { appliedTag } from './test-support';
import { TAG_COLOR_ORDER } from '@/lib/design/tokens';

const ME = { id: 'me', full_name: 'Me', role: 'RESEARCHER' as const };
const THEM = { id: 'them', full_name: 'Them', role: 'REVIEWER' as const };

describe('TAG_STYLES', () => {
  it('has a style for every palette slot, each its own hue', () => {
    expect(Object.keys(TAG_STYLES).sort()).toEqual([...TAG_COLOR_ORDER].sort());
    expect(new Set(Object.values(TAG_STYLES).map((style) => style.dot)).size).toBe(8);
  });
});

describe('ownTagIds', () => {
  it('returns only the caller’s tags', () => {
    const tags = [
      appliedTag({ id: 'a', tagged_by: ME }),
      appliedTag({ id: 'b', tagged_by: THEM }),
      appliedTag({ id: 'c', tagged_by: ME }),
    ];
    expect(ownTagIds(tags, 'me')).toEqual(['a', 'c']);
  });
});

describe('toggleTag', () => {
  it('adds a tag that is not there, keeping order', () => {
    expect(toggleTag(['a'], 'b')).toEqual({ ok: true, ids: ['a', 'b'] });
  });

  it('removes a tag that is there', () => {
    expect(toggleTag(['a', 'b'], 'a')).toEqual({ ok: true, ids: ['b'] });
  });

  it('can never produce a repeated id', () => {
    const first = toggleTag([], 'a');
    expect(first.ok && toggleTag(first.ids, 'a')).toEqual({ ok: true, ids: [] });
  });

  it('refuses a twenty-first tag', () => {
    const full = Array.from({ length: MAX_TAGS_PER_TURN }, (_, index) => `t-${index}`);
    expect(toggleTag(full, 'extra')).toEqual({ ok: false, reason: 'limit' });
    expect(toggleTag(full, 't-0').ok).toBe(true);
  });
});

describe('groupTags', () => {
  it('shows one chip per name, however many people applied it', () => {
    const groups = groupTags(
      [
        appliedTag({ id: 'a', name: 'Urgent', tagged_by: THEM, color: 'ORANGE' }),
        appliedTag({ id: 'b', name: 'urgent', tagged_by: ME, color: 'PINK' }),
      ],
      'me',
    );
    expect(groups).toHaveLength(1);
    expect(groups[0]).toMatchObject({ mine: true, color: 'PINK', name: 'urgent' });
    expect(groups[0]?.appliedBy.map((person) => person.id)).toEqual(['them', 'me']);
  });

  it('marks a chip as not mine when only others applied it', () => {
    const [group] = groupTags([appliedTag({ tagged_by: THEM })], 'me');
    expect(group?.mine).toBe(false);
  });

  it('sorts by name', () => {
    const groups = groupTags(
      [appliedTag({ id: '1', name: 'zeta' }), appliedTag({ id: '2', name: 'alpha' })],
      'me',
    );
    expect(groups.map((group) => group.name)).toEqual(['alpha', 'zeta']);
  });

  it('returns nothing for no tags', () => {
    expect(groupTags([], 'me')).toEqual([]);
  });
});

describe('toggleOwnTag', () => {
  const urgent = { id: 'urgent', name: 'urgent', color: 'ORANGE' as const };
  const theirs = appliedTag({ id: 'theirs', name: 'theirs', tagged_by: THEM });

  it('adds the caller’s tag and leaves everyone else’s alone', () => {
    const result = toggleOwnTag([theirs], urgent, ME, '2026-03-01T10:00:00.000Z');
    expect(result.ok).toBe(true);
    if (!result.ok) return;
    expect(result.applied).toBe(true);
    expect(result.ownIds).toEqual(['urgent']);
    expect(result.tags.map((tag) => tag.id)).toEqual(['theirs', 'urgent']);
    expect(result.tags[1]).toMatchObject({ tagged_by: ME, name: 'urgent', color: 'ORANGE' });
  });

  it('removes only the caller’s own copy', () => {
    const mine = appliedTag({ id: 'urgent', tagged_by: ME });
    const result = toggleOwnTag([mine, theirs], urgent, ME, 'now');
    expect(result.ok && result.applied).toBe(false);
    expect(result.ok && result.tags.map((tag) => tag.id)).toEqual(['theirs']);
    expect(result.ok && result.ownIds).toEqual([]);
  });

  it('refuses past the limit', () => {
    const full = Array.from({ length: MAX_TAGS_PER_TURN }, (_, index) =>
      appliedTag({ id: `t-${index}`, tagged_by: ME }),
    );
    expect(toggleOwnTag(full, urgent, ME, 'now')).toEqual({ ok: false, reason: 'limit' });
  });
});
