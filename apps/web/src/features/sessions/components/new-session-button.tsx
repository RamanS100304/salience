'use client';

import { Plus } from 'lucide-react';
import { useRouter } from 'next/navigation';
import * as React from 'react';

import { Button, type ButtonProps } from '@/components/ui/button';

import { SessionFormDialog } from './session-form-dialog';

/**
 * Start a conversation under a known subject.
 *
 * The subject is always known, because a conversation is only ever created from
 * that subject's page — which is why there is no subject picker in the form. A
 * combobox over every pseudonym would be a control whose only purpose is to
 * re-answer a question the URL has already answered.
 */
export function NewSessionButton({
  personId,
  label = 'New conversation',
  ...props
}: ButtonProps & { personId: string; label?: string }) {
  const router = useRouter();
  const [open, setOpen] = React.useState(false);

  return (
    <>
      <Button onClick={() => setOpen(true)} {...props}>
        <Plus aria-hidden />
        {label}
      </Button>

      <SessionFormDialog
        open={open}
        onOpenChange={setOpen}
        personId={personId}
        onSaved={(session) => router.push(`/persons/${personId}/sessions/${session.id}`)}
      />
    </>
  );
}
