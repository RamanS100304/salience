'use client';

import { Plus } from 'lucide-react';
import { useRouter } from 'next/navigation';
import * as React from 'react';

import { Button, type ButtonProps } from '@/components/ui/button';

import { PersonFormDialog } from './person-form-dialog';

/**
 * The create affordance, wherever it appears.
 *
 * Rendered in the page header and again inside the list's empty state. Two
 * instances rather than one lifted dialog, because Radix only mounts a dialog's
 * contents while it is open — the cost is a button, and the benefit is that
 * neither call site has to thread open-state down to the other.
 *
 * Creating a subject navigates to it. Nobody creates a subject as the end of a
 * task; they create one in order to put a conversation in it, and leaving the
 * user on a list to hunt for the row they just made is a step for nothing.
 */
export function NewPersonButton({
  label = 'New subject',
  ...props
}: ButtonProps & { label?: string }) {
  const router = useRouter();
  const [open, setOpen] = React.useState(false);

  return (
    <>
      <Button onClick={() => setOpen(true)} {...props}>
        <Plus aria-hidden />
        {label}
      </Button>

      <PersonFormDialog
        open={open}
        onOpenChange={setOpen}
        onSaved={(person) => router.push(`/persons/${person.id}`)}
      />
    </>
  );
}
