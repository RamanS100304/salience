'use client';

import { MoreHorizontal, Pencil, Trash2 } from 'lucide-react';
import { useRouter } from 'next/navigation';
import * as React from 'react';

import { ConfirmDialog } from '@/components/shared/confirm-dialog';
import { Button } from '@/components/ui/button';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { notify } from '@/lib/toast';
import type { Person } from '@/types/api';

import { deletePersonAction } from '../actions';
import { PersonFormDialog } from './person-form-dialog';

/**
 * Edit and delete for one subject.
 *
 * Rendered in the list's action column and again on the detail page's header,
 * so the same two operations are reachable from wherever the user is looking.
 *
 * `afterDelete` distinguishes the two: deleting from the list leaves the user on
 * the list, and deleting from the detail page has to navigate away, because the
 * page they are on has just stopped existing.
 */
interface PersonRowActionsProps {
  person: Person;
  afterDelete?: 'stay' | 'navigate';
}

export function PersonRowActions({ person, afterDelete = 'stay' }: PersonRowActionsProps) {
  const router = useRouter();
  const [editing, setEditing] = React.useState(false);
  const [confirming, setConfirming] = React.useState(false);

  async function handleDelete() {
    const result = await deletePersonAction(person.id);

    if (!result.ok) {
      notify.error('Could not delete this subject', result.message);
      // Thrown so `ConfirmDialog` keeps itself open: the failure is reported
      // where the user is looking rather than behind a dismissed dialog.
      throw new Error(result.message);
    }

    notify.success('Subject deleted', `${person.code} and its conversations were archived.`);
    if (afterDelete === 'navigate') router.push('/persons');
  }

  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button variant="ghost" size="icon" aria-label={`Actions for ${person.code}`}>
            <MoreHorizontal aria-hidden />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          <DropdownMenuItem onSelect={() => setEditing(true)}>
            <Pencil aria-hidden />
            Edit
          </DropdownMenuItem>
          <DropdownMenuItem
            onSelect={() => setConfirming(true)}
            className="text-destructive focus:text-destructive"
          >
            <Trash2 aria-hidden />
            Delete
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>

      <PersonFormDialog open={editing} onOpenChange={setEditing} person={person} />

      <ConfirmDialog
        open={confirming}
        onOpenChange={setConfirming}
        title={`Delete ${person.code}?`}
        description={
          <>
            This archives the subject and every conversation under it. Nothing is destroyed — the
            records keep their audit trail — and the code “{person.code}” becomes available to use
            again.
          </>
        }
        confirmLabel="Delete subject"
        onConfirm={handleDelete}
      />
    </>
  );
}
