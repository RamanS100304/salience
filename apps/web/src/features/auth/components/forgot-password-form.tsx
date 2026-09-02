'use client';

import { useActionState } from 'react';

import { Input } from '@/components/ui/input';
import { forgotPasswordAction } from '@/features/auth/actions';
import { initialFormState } from '@/features/auth/form-state';
import { Field } from '@/features/auth/components/field';
import { FormAlert } from '@/features/auth/components/form-alert';
import { SubmitButton } from '@/features/auth/components/submit-button';

export function ForgotPasswordForm() {
  const [state, formAction] = useActionState(forgotPasswordAction, initialFormState);

  // The success copy is deliberately non-committal: confirming that an address
  // is registered would turn this form into a way to enumerate accounts.
  if (state.status === 'success') {
    return (
      <div className="space-y-4">
        <FormAlert state={state} />
        <p className="text-muted-foreground text-sm leading-relaxed">
          The link expires in 30 minutes and can be used once. If nothing arrives, check the address
          and try again.
        </p>
      </div>
    );
  }

  return (
    <form action={formAction} className="space-y-5" noValidate>
      <FormAlert state={state} />

      <Field
        name="email"
        label="Email"
        error={state.fieldErrors?.email}
        hint="We'll send a reset link if an account exists for this address."
      >
        {(field) => (
          <Input
            {...field}
            type="email"
            autoComplete="email"
            placeholder="you@organisation.org"
            defaultValue={state.values?.email ?? ''}
            required
            autoFocus
          />
        )}
      </Field>

      <SubmitButton className="w-full" pendingLabel="Sending…">
        Send reset link
      </SubmitButton>
    </form>
  );
}
