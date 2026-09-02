'use client';

import { useActionState } from 'react';

import { resetPasswordAction } from '@/features/auth/actions';
import { initialFormState } from '@/features/auth/form-state';
import { FormAlert } from '@/features/auth/components/form-alert';
import { PasswordField } from '@/features/auth/components/password-field';
import { SubmitButton } from '@/features/auth/components/submit-button';

export function ResetPasswordForm({ token }: { token: string }) {
  const [state, formAction] = useActionState(resetPasswordAction, initialFormState);

  return (
    <form action={formAction} className="space-y-5" noValidate>
      <input type="hidden" name="token" value={token} />

      <FormAlert state={state} />

      <PasswordField
        name="new_password"
        label="New password"
        error={state.fieldErrors?.new_password ?? state.fieldErrors?.token}
        autoComplete="new-password"
        showStrength
      />

      <SubmitButton className="w-full" pendingLabel="Updating…">
        Set new password
      </SubmitButton>

      <p className="text-muted-foreground text-xs leading-relaxed">
        Changing your password signs out every device, including this one.
      </p>
    </form>
  );
}
