'use client';

import { Loader2 } from 'lucide-react';
import * as React from 'react';

import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';

/**
 * The confirmation step in front of a destructive action.
 *
 * One component rather than a dialog per call site, for the reason every other
 * shared primitive exists: the wording, the button order and the pending state
 * are the parts that get forgotten, and forgetting them on a delete is worse
 * than forgetting them anywhere else.
 *
 * Three details are deliberate:
 *
 * * **Cancel is the default focus.** Radix focuses the first tabbable element,
 *   and the footer puts Cancel first in the DOM. Someone who hits Enter out of
 *   habit does not delete a conversation.
 * * **The confirm label names the action**, never "OK" — "Delete person" tells
 *   you what the button does when the dialog title has scrolled out of view on
 *   a phone.
 * * **The dialog stays open while the action is in flight** and closes only on
 *   success, so a failure is reported where the user is looking rather than
 *   behind a dialog that has already dismissed itself.
 */
interface ConfirmDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description: React.ReactNode;
  /** Names the action, e.g. "Delete person". */
  confirmLabel: string;
  cancelLabel?: string;
  variant?: 'destructive' | 'default';
  /** Rejecting leaves the dialog open; the caller reports the failure. */
  onConfirm: () => void | Promise<void>;
}

export function ConfirmDialog({
  open,
  onOpenChange,
  title,
  description,
  confirmLabel,
  cancelLabel = 'Cancel',
  variant = 'destructive',
  onConfirm,
}: ConfirmDialogProps) {
  const [pending, setPending] = React.useState(false);

  async function handleConfirm() {
    setPending(true);
    try {
      await onConfirm();
      onOpenChange(false);
    } catch {
      // A rejection means "stay open": the caller has already said what went
      // wrong (the contract on `onConfirm`). Caught here so it does not also
      // surface as an unhandled rejection.
    } finally {
      setPending(false);
    }
  }

  return (
    <Dialog
      open={open}
      // Ignore a dismiss while the action is running: closing mid-flight would
      // leave the user with no idea whether it happened.
      onOpenChange={(next) => {
        if (!pending) onOpenChange(next);
      }}
    >
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{description}</DialogDescription>
        </DialogHeader>

        <DialogFooter>
          <DialogClose asChild>
            <Button type="button" variant="outline" disabled={pending}>
              {cancelLabel}
            </Button>
          </DialogClose>
          <Button
            type="button"
            variant={variant}
            onClick={() => void handleConfirm()}
            disabled={pending}
            aria-busy={pending}
          >
            {pending ? <Loader2 className="animate-spin" aria-hidden /> : null}
            {confirmLabel}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
