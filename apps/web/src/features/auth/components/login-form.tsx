'use client';

import Link from 'next/link';
import { useActionState } from 'react';

import { Checkbox } from '@/components/ui/checkbox';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { loginAction } from '@/features/auth/actions';
import { initialFormState } from '@/features/auth/form-state';
import { Field } from '@/features/auth/components/field';
import { FormAlert } from '@/features/auth/components/form-alert';
import { PasswordField } from '@/features/auth/components/password-field';
import { SubmitButton } from '@/features/auth/components/submit-button';

export function LoginForm({ next }: { next?: string }) {
  const [state, formAction] = useActionState(loginAction, initialFormState);

  return (
    <form action={formAction} className="space-y-5" noValidate>
      {next ? <input type="hidden" name="next" value={next} /> : null}

      <FormAlert state={state} />

      <Field name="email" label="Email" error={state.fieldErrors?.email}>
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

      <PasswordField error={state.fieldErrors?.password} autoComplete="current-password" />

      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Checkbox
            id="remember_me"
            name="remember_me"
            defaultChecked={state.values?.remember_me === 'on'}
          />
          <Label htmlFor="remember_me" className="text-muted-foreground font-normal">
            Keep me signed in
          </Label>
        </div>
        <Link
          href="/forgot-password"
          className="text-muted-foreground hover:text-foreground text-sm underline-offset-4 transition-colors hover:underline"
        >
          Forgot password?
        </Link>
      </div>

      <SubmitButton className="w-full" pendingLabel="Signing in…">
        Sign in
      </SubmitButton>
    </form>
  );
}
