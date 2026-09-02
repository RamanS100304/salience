'use client';

import { useActionState } from 'react';

import { Input } from '@/components/ui/input';
import { signupAction } from '@/features/auth/actions';
import { initialFormState } from '@/features/auth/form-state';
import { Field } from '@/features/auth/components/field';
import { FormAlert } from '@/features/auth/components/form-alert';
import { PasswordField } from '@/features/auth/components/password-field';
import { SubmitButton } from '@/features/auth/components/submit-button';

export function SignupForm() {
  const [state, formAction] = useActionState(signupAction, initialFormState);

  return (
    <form action={formAction} className="space-y-5" noValidate>
      <FormAlert state={state} />

      <Field name="full_name" label="Full name" error={state.fieldErrors?.full_name}>
        {(field) => (
          <Input
            {...field}
            autoComplete="name"
            placeholder="Rita Researcher"
            defaultValue={state.values?.full_name ?? ''}
            required
            autoFocus
          />
        )}
      </Field>

      <Field
        name="email"
        label="Email"
        error={state.fieldErrors?.email}
        hint="Used to sign in and to recover your account."
      >
        {(field) => (
          <Input
            {...field}
            type="email"
            autoComplete="email"
            placeholder="you@organisation.org"
            defaultValue={state.values?.email ?? ''}
            required
          />
        )}
      </Field>

      <PasswordField error={state.fieldErrors?.password} autoComplete="new-password" showStrength />

      <SubmitButton className="w-full" pendingLabel="Creating your account…">
        Create account
      </SubmitButton>

      <p className="text-muted-foreground text-xs leading-relaxed">
        New accounts are created with the <span className="text-foreground">Researcher</span> role.
        An administrator can change it afterwards.
      </p>
    </form>
  );
}
