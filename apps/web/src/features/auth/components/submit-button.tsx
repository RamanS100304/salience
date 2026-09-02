'use client';

import { Loader2 } from 'lucide-react';
import { useFormStatus } from 'react-dom';

import { Button, type ButtonProps } from '@/components/ui/button';

interface SubmitButtonProps extends Omit<ButtonProps, 'type'> {
  pendingLabel?: string;
}

/**
 * A submit button that knows when its own form is in flight.
 *
 * `useFormStatus` reads the state of the enclosing form, so no page has to
 * thread an `isSubmitting` flag down through props. Disabling while pending is
 * what prevents a double submission creating two accounts.
 */
export function SubmitButton({
  children,
  pendingLabel = 'Working…',
  disabled,
  ...props
}: SubmitButtonProps) {
  const { pending } = useFormStatus();

  return (
    <Button type="submit" disabled={pending || disabled} aria-busy={pending} {...props}>
      {pending ? (
        <>
          <Loader2 className="animate-spin" aria-hidden />
          {pendingLabel}
        </>
      ) : (
        children
      )}
    </Button>
  );
}
