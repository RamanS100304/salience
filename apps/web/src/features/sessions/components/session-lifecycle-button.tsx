'use client';

import { Loader2, Lock, Unlock } from 'lucide-react';
import * as React from 'react';

import { Button, type ButtonProps } from '@/components/ui/button';
import { notify } from '@/lib/toast';
import type { ConversationSession } from '@/types/api';

import { setSessionStatusAction } from '../actions';

/**
 * Close or reopen a conversation, as one control that knows which it is.
 *
 * Used twice: in the conversation's header, and inside the composer's refusal
 * when the conversation is closed. Both are the same operation, and a user who
 * is told "reopen it to add turns" should be able to do that without hunting
 * for the control the sentence is describing.
 *
 * It sends only `status`, never the whole form. `SessionService.update` stamps
 * `ended_at` when a conversation closes, but only if the request does not carry
 * one — so a close that went through the edit form would suppress the stamp and
 * leave a closed conversation with no duration.
 */
export function SessionLifecycleButton({
  personId,
  session,
  ...props
}: ButtonProps & { personId: string; session: ConversationSession }) {
  const [pending, setPending] = React.useState(false);
  const isClosed = session.status === 'CLOSED';

  async function toggle() {
    setPending(true);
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
          : 'It refuses new messages, so its figures are final and safe to report on.',
      );
    } finally {
      setPending(false);
    }
  }

  return (
    <Button
      variant="outline"
      onClick={() => void toggle()}
      disabled={pending}
      aria-busy={pending}
      {...props}
    >
      {pending ? (
        <Loader2 className="animate-spin" aria-hidden />
      ) : isClosed ? (
        <Unlock aria-hidden />
      ) : (
        <Lock aria-hidden />
      )}
      {isClosed ? 'Reopen' : 'Close'}
    </Button>
  );
}
