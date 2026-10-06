import type { Annotator, AppliedTag, Tag, TagColor } from '@/types/api';

import { MAX_TAGS_PER_TURN } from './schemas';

/**
 * Tag rules the interface applies, kept out of components so they can be tested.
 *
 * A tag belongs to the person who made it, and a turn can carry tags from
 * several people (ADR-045). So every question about a turn's tags is really two:
 * which are mine — the only ones I can change — and which are everyone's.
 */

/** Tailwind classes per palette slot. Static strings, so the compiler can see them. */
export const TAG_STYLES: Record<TagColor, { readonly dot: string; readonly chip: string }> = {
  SLATE: { dot: 'bg-tag-slate', chip: 'border-tag-slate/40 bg-tag-slate/15' },
  BLUE: { dot: 'bg-tag-blue', chip: 'border-tag-blue/40 bg-tag-blue/15' },
  TEAL: { dot: 'bg-tag-teal', chip: 'border-tag-teal/40 bg-tag-teal/15' },
  GREEN: { dot: 'bg-tag-green', chip: 'border-tag-green/40 bg-tag-green/15' },
  AMBER: { dot: 'bg-tag-amber', chip: 'border-tag-amber/40 bg-tag-amber/15' },
  ORANGE: { dot: 'bg-tag-orange', chip: 'border-tag-orange/40 bg-tag-orange/15' },
  PINK: { dot: 'bg-tag-pink', chip: 'border-tag-pink/40 bg-tag-pink/15' },
  PURPLE: { dot: 'bg-tag-purple', chip: 'border-tag-purple/40 bg-tag-purple/15' },
};

/** The ids of the tags `userId` applied. These are the set `PUT` replaces. */
export function ownTagIds(tags: readonly AppliedTag[], userId: string): string[] {
  return tags.filter((tag) => tag.tagged_by.id === userId).map((tag) => tag.id);
}

export type ToggleResult =
  { readonly ok: true; readonly ids: string[] } | { readonly ok: false; readonly reason: 'limit' };

/**
 * Add `tagId` to `current`, or remove it if present.
 *
 * Order is preserved and nothing repeats: the API refuses a repeated id, and a
 * double-click on a tag must not be able to send one.
 */
export function toggleTag(current: readonly string[], tagId: string): ToggleResult {
  if (current.includes(tagId)) {
    return { ok: true, ids: current.filter((id) => id !== tagId) };
  }
  if (current.length >= MAX_TAGS_PER_TURN) return { ok: false, reason: 'limit' };
  return { ok: true, ids: [...current, tagId] };
}

/** One label on a turn, with everyone who applied a tag of that name. */
export interface TagGroup {
  /** Case-insensitive identity, as the API compares names. */
  readonly key: string;
  readonly name: string;
  readonly color: TagColor;
  readonly appliedBy: readonly Annotator[];
  /** Whether the caller is one of them. */
  readonly mine: boolean;
}

/**
 * Collapse a turn's tags into one chip per name.
 *
 * Two reviewers who each have an "urgent" tag have two different tags (one per
 * vocabulary), but showing "urgent" twice says nothing a reader wants to know.
 * One chip, with both names behind it, does. The caller's own tag decides the
 * colour when they have one, so the chip they can click matches the picker.
 */
export function groupTags(tags: readonly AppliedTag[], userId: string): TagGroup[] {
  const groups = new Map<string, TagGroup>();

  for (const tag of tags) {
    const key = tag.name.trim().toLocaleLowerCase();
    const mine = tag.tagged_by.id === userId;
    const existing = groups.get(key);

    if (!existing) {
      groups.set(key, {
        key,
        name: tag.name,
        color: tag.color,
        appliedBy: [tag.tagged_by],
        mine,
      });
      continue;
    }

    groups.set(key, {
      ...existing,
      color: mine ? tag.color : existing.color,
      name: mine ? tag.name : existing.name,
      appliedBy: existing.appliedBy.some((person) => person.id === tag.tagged_by.id)
        ? existing.appliedBy
        : [...existing.appliedBy, tag.tagged_by],
      mine: existing.mine || mine,
    });
  }

  return [...groups.values()].sort((a, b) => a.name.localeCompare(b.name));
}

export type OwnToggle =
  | {
      readonly ok: true;
      /** Everyone's tags on the turn after the change, as the cache should show them. */
      readonly tags: AppliedTag[];
      /** The caller's own ids after the change — the body of the `PUT`. */
      readonly ownIds: string[];
      readonly applied: boolean;
    }
  | { readonly ok: false; readonly reason: 'limit' };

/**
 * Apply or remove one of the caller's tags on a turn, as the cache should look
 * *before* the server has answered.
 *
 * Everyone else's tags are carried through untouched, because `PUT` replaces the
 * caller's own and nothing more (ADR-045). `now` is passed in so the result is
 * a pure function of its arguments; the server's response replaces this guess,
 * including the real `tagged_at`.
 */
export function toggleOwnTag(
  tags: readonly AppliedTag[],
  tag: Pick<Tag, 'id' | 'name' | 'color'>,
  viewer: Annotator,
  now: string,
): OwnToggle {
  const own = ownTagIds(tags, viewer.id);
  const toggled = toggleTag(own, tag.id);
  if (!toggled.ok) return toggled;

  const applied = toggled.ids.includes(tag.id);
  const next = applied
    ? [...tags, { id: tag.id, name: tag.name, color: tag.color, tagged_by: viewer, tagged_at: now }]
    : tags.filter((existing) => !(existing.id === tag.id && existing.tagged_by.id === viewer.id));

  return { ok: true, tags: next, ownIds: toggled.ids, applied };
}
