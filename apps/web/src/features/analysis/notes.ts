import type { InfiniteData } from '@tanstack/react-query';

import type { Annotator, Permission, ReviewerNote, ReviewerNotePage, Role } from '@/types/api';

/**
 * Who may do what to a note, and how an edit is described.
 *
 * Mirrors `ConversationAccessPolicy.can_manage_note` in the API: the author may
 * change their own note, and an administrator (`note:moderate`) may change any.
 * It is repeated here only to decide which controls to *draw* (frontend
 * invariant 10) — the API still refuses anyone else with 403 `NOT_NOTE_AUTHOR`,
 * so a stale permission list cannot let a wrong edit through.
 */

interface Actor {
  readonly id: string;
  readonly permissions: readonly Permission[];
}

/** How a role is named beside a note or a tag. Keyed by the generated `Role`, so a new role is a compile error. */
export const ROLE_LABELS: Record<Role, string> = {
  ADMIN: 'Admin',
  RESEARCHER: 'Researcher',
  REVIEWER: 'Reviewer',
};

export function canManageNote(note: Pick<ReviewerNote, 'author'>, actor: Actor): boolean {
  return note.author.id === actor.id || actor.permissions.includes('note:moderate');
}

export function isEdited(note: Pick<ReviewerNote, 'edited_at'>): boolean {
  return note.edited_at !== null;
}

/**
 * The editor, when it is someone other than the author.
 *
 * Only an administrator can edit another person's note, and that must never
 * pass unnoticed: a note that reads as one reviewer's judgement but was changed
 * by someone else misattributes what the reviewer thought. An author editing
 * their own note needs no such line.
 */
export function editedByAnother(
  note: Pick<ReviewerNote, 'author' | 'edited_by'>,
): Annotator | null {
  const editor = note.edited_by;
  return editor && editor.id !== note.author.id ? editor : null;
}

/** Replace one note in a thread, keeping order. Unknown ids leave the thread alone. */
export function replaceNote(notes: readonly ReviewerNote[], updated: ReviewerNote): ReviewerNote[] {
  return notes.map((note) => (note.id === updated.id ? updated : note));
}

export function removeNote(notes: readonly ReviewerNote[], noteId: string): ReviewerNote[] {
  return notes.filter((note) => note.id !== noteId);
}

// ----------------------------------------------------------- thread cache --

/** A turn's notes as React Query holds them: numbered pages, oldest first. */
export type NoteThread = InfiniteData<ReviewerNotePage, number>;

export function threadNotes(data: NoteThread | undefined): ReviewerNote[] {
  return data?.pages.flatMap((page) => page.items) ?? [];
}

/** How many notes the turn has, by the server's count rather than what is loaded. */
export function threadTotal(data: NoteThread | undefined): number | null {
  return data?.pages.at(-1)?.meta.total_items ?? null;
}

function mapThread(
  data: NoteThread,
  transform: (items: ReviewerNote[]) => ReviewerNote[],
  totalDelta: number,
): NoteThread {
  return {
    ...data,
    pages: data.pages.map((page) => ({
      ...page,
      items: transform(page.items),
      meta: { ...page.meta, total_items: Math.max(0, page.meta.total_items + totalDelta) },
    })),
  };
}

/**
 * Add a freshly created note to the end of the thread.
 *
 * Only valid when the whole thread is loaded: notes are oldest-first, so a new
 * one belongs after every page, and appending it to the last *loaded* page when
 * more exist would put it in the middle. The caller checks `hasNextPage` and
 * refetches instead in that case.
 */
export function appendToThread(
  data: NoteThread | undefined,
  note: ReviewerNote,
): NoteThread | undefined {
  if (!data) return data;
  const last = data.pages.length - 1;
  return {
    ...data,
    pages: data.pages.map((page, index) => ({
      ...page,
      items: index === last ? [...page.items, note] : page.items,
      meta: { ...page.meta, total_items: page.meta.total_items + 1 },
    })),
  };
}

export function replaceInThread(
  data: NoteThread | undefined,
  note: ReviewerNote,
): NoteThread | undefined {
  return data && mapThread(data, (items) => replaceNote(items, note), 0);
}

export function removeFromThread(
  data: NoteThread | undefined,
  noteId: string,
): NoteThread | undefined {
  if (!data) return data;
  const present = threadNotes(data).some((note) => note.id === noteId);
  return mapThread(data, (items) => removeNote(items, noteId), present ? -1 : 0);
}
