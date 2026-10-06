import { describe, expect, it } from 'vitest';

import {
  type NoteThread,
  appendToThread,
  canManageNote,
  editedByAnother,
  isEdited,
  removeFromThread,
  removeNote,
  replaceInThread,
  replaceNote,
  threadNotes,
  threadTotal,
} from './notes';
import { T0, T1 } from './test-support';
import type { Annotator, ReviewerNote } from '@/types/api';

const AUTHOR: Annotator = { id: 'author', full_name: 'Asha Rao', role: 'REVIEWER' };
const ADMIN: Annotator = { id: 'admin', full_name: 'Root Admin', role: 'ADMIN' };

function note(overrides: Partial<ReviewerNote> = {}): ReviewerNote {
  return {
    id: 'n-1',
    message_id: 'm-1',
    body: 'Escalation here.',
    revision: 1,
    author: AUTHOR,
    edited_by: null,
    edited_at: null,
    created_at: T0,
    updated_at: T0,
    ...overrides,
  };
}

describe('canManageNote', () => {
  it('lets the author manage their own note', () => {
    expect(canManageNote(note(), { id: 'author', permissions: ['note:write'] })).toBe(true);
  });

  it('lets a moderator manage anyone’s', () => {
    expect(
      canManageNote(note(), { id: 'admin', permissions: ['note:write', 'note:moderate'] }),
    ).toBe(true);
  });

  it('refuses everyone else', () => {
    expect(canManageNote(note(), { id: 'other', permissions: ['note:write'] })).toBe(false);
  });
});

describe('editedByAnother', () => {
  it('is null for a note nobody has edited', () => {
    expect(editedByAnother(note())).toBeNull();
    expect(isEdited(note())).toBe(false);
  });

  it('is null when the author edited their own note', () => {
    const own = note({ edited_by: AUTHOR, edited_at: T1, revision: 2 });
    expect(editedByAnother(own)).toBeNull();
    expect(isEdited(own)).toBe(true);
  });

  it('names the editor when it was someone else', () => {
    expect(editedByAnother(note({ edited_by: ADMIN, edited_at: T1, revision: 2 }))).toEqual(ADMIN);
  });
});

describe('thread helpers', () => {
  const thread = [note({ id: 'a' }), note({ id: 'b' })];

  it('replaces a note in place', () => {
    expect(replaceNote(thread, note({ id: 'b', body: 'New' })).map((n) => n.body)).toEqual([
      'Escalation here.',
      'New',
    ]);
  });

  it('removes a note by id and ignores unknown ids', () => {
    expect(removeNote(thread, 'a').map((n) => n.id)).toEqual(['b']);
    expect(removeNote(thread, 'zzz')).toHaveLength(2);
  });
});

describe('thread cache', () => {
  const page = (items: ReviewerNote[], total = items.length): NoteThread['pages'][number] => ({
    items,
    meta: {
      page: 1,
      page_size: 50,
      total_items: total,
      total_pages: 1,
      has_next: false,
      has_previous: false,
    },
  });
  const thread = (...items: ReviewerNote[]): NoteThread => ({
    pages: [page(items)],
    pageParams: [1],
  });

  it('appends to the end and counts it', () => {
    const next = appendToThread(thread(note({ id: 'a' })), note({ id: 'b' }));
    expect(threadNotes(next).map((n) => n.id)).toEqual(['a', 'b']);
    expect(threadTotal(next)).toBe(2);
  });

  it('replaces without changing the count', () => {
    const next = replaceInThread(
      thread(note({ id: 'a' })),
      note({ id: 'a', body: 'Changed', revision: 2 }),
    );
    expect(threadNotes(next)[0]).toMatchObject({ body: 'Changed', revision: 2 });
    expect(threadTotal(next)).toBe(1);
  });

  it('removes and counts it, but only when it was there', () => {
    const data = thread(note({ id: 'a' }), note({ id: 'b' }));
    expect(threadTotal(removeFromThread(data, 'a'))).toBe(1);
    expect(threadTotal(removeFromThread(data, 'zzz'))).toBe(2);
  });

  it('handles a thread that has not loaded', () => {
    expect(appendToThread(undefined, note())).toBeUndefined();
    expect(threadNotes(undefined)).toEqual([]);
    expect(threadTotal(undefined)).toBeNull();
  });
});
