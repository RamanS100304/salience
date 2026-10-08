'use client';

import { Lock, MoreHorizontal, Pencil, Trash2, Unlock } from 'lucide-react';
import { useRouter } from 'next/navigation';
import * as React from 'react';

import { ConfirmDialog } from '@/components/shared/confirm-dialog';
import { Button } from '@/components/ui/button';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { notify } from '@/lib/toast';
import type { ConversationSession } from '@/types/api';

import { deleteSessionAction, setSessionStatusAction } from '../actions';
import { SessionFormDialog } from './session-form-dialog';

/**
 * Edit, close/reopen and delete for one conversation.
 *
 * Closing and reopening are offered here rather than buried in the edit form
 * because they are the two operations that change what the product will *let
 * you do* — a closed conversation refuses new turns — and an operation with
 * that much consequence should be one click from the row it applies to.
 */
interface SessionRowActionsProps {
  personId: string;
  session: ConversationSession;
  afterDelete?: 'stay' | 'navigate';
}

export function SessionRowActions({
  personId,
  session,
  afterDelete = 'stay',
}: SessionRowActionsProps) {
  const router = useRouter();
  const [editing, setEditing] = React.useState(false);
  const [confirming, setConfirming] = React.useState(false);
  const [busy, setBusy] = React.useState(false);

  const isClosed = session.status === 'CLOSED';

  async function toggleClosed() {
    setBusy(true);
    try {
      const result = await setSessionStatusAction(
        personId,
        session.id,
        isClosed ? 'ACTIVE' : 'CLOSED',
      );
      if (!result.ok) {
        notify.error('Could not change the status', result.message);
        return;
      }
      notify.success(
        isClosed ? 'Conversation reopened' : 'Conversation closed',
        isClosed
          ? 'It accepts new messages again.'
          : 'It refuses new messages and is safe to report on.',
      );
    } finally {
      setBusy(false);
    }
  }

  async function handleDelete() {
    const result = await deleteSessionAction(personId, session.id);
    if (!result.ok) {
      notify.error('Could not delete this conversation', result.message);
      throw new Error(result.message);
    }
    notify.success('Conversation deleted', session.title);
    if (afterDelete === 'navigate') router.push(`/persons/${personId}`);
  }

  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button
            variant="ghost"
            size="icon"
            disabled={busy}
            aria-label={`Actions for ${session.title}`}
          >
            <MoreHorizontal aria-hidden />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          <DropdownMenuItem onSelect={() => setEditing(true)}>
            <Pencil aria-hidden />
            Edit
          </DropdownMenuItem>
          <DropdownMenuItem onSelect={() => void toggleClosed()}>
            {isClosed ? <Unlock aria-hidden /> : <Lock aria-hidden />}
            {isClosed ? 'Reopen' : 'Close'}
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuItem
            onSelect={() => setConfirming(true)}
            className="text-destructive focus:text-destructive"
          >
            <Trash2 aria-hidden />
            Delete
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>

      <SessionFormDialog
        open={editing}
        onOpenChange={setEditing}
        personId={personId}
        session={session}
      />

      <ConfirmDialog
        open={confirming}
        onOpenChange={setConfirming}
        title={`Delete “${session.title}”?`}
        description={
          <>
            This archives the conversation and its {session.message_count}{' '}
            {session.message_count === 1 ? 'message' : 'messages'}. Nothing is destroyed — the
            records keep their audit trail — but the conversation stops appearing in lists,
            analytics and reports.
          </>
        }
        confirmLabel="Delete conversation"
        onConfirm={handleDelete}
      />
    </>
  );
}
