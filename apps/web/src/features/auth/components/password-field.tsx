'use client';

import { Eye, EyeOff } from 'lucide-react';
import { useState } from 'react';

import { Input } from '@/components/ui/input';
import { Field } from '@/features/auth/components/field';
import { MIN_PASSWORD_LENGTH, passwordStrength } from '@/features/auth/schemas';
import { cn } from '@/lib/utils';

interface PasswordFieldProps {
  name?: string;
  label?: string;
  error?: string;
  autoComplete?: 'current-password' | 'new-password';
  /** Show the strength meter. Only meaningful when choosing a password. */
  showStrength?: boolean;
}

const STRENGTH_STYLES = ['bg-destructive', 'bg-risk-medium', 'bg-risk-low', 'bg-risk-low'] as const;

/**
 * A password input with a reveal toggle and, when choosing one, a strength hint.
 *
 * The toggle exists because forcing people to type a long passphrase blind is
 * exactly what pushes them towards short ones. The meter advises and never
 * blocks — the schema decides what is acceptable.
 */
export function PasswordField({
  name = 'password',
  label = 'Password',
  error,
  autoComplete = 'current-password',
  showStrength = false,
}: PasswordFieldProps) {
  const [visible, setVisible] = useState(false);
  const [value, setValue] = useState('');
  const strength = passwordStrength(value);

  return (
    <div className="space-y-2">
      <Field
        name={name}
        label={label}
        error={error}
        hint={
          showStrength && !error
            ? `At least ${MIN_PASSWORD_LENGTH} characters. A memorable phrase beats a short, complicated word.`
            : undefined
        }
      >
        {(field) => (
          <div className="relative">
            <Input
              {...field}
              type={visible ? 'text' : 'password'}
              autoComplete={autoComplete}
              required
              className="pr-10"
              value={showStrength ? value : undefined}
              onChange={showStrength ? (event) => setValue(event.target.value) : undefined}
            />
            <button
              type="button"
              onClick={() => setVisible((current) => !current)}
              className="text-muted-foreground hover:text-foreground focus-visible:ring-ring/40 absolute inset-y-0 right-0 flex w-10 items-center justify-center rounded-r-lg transition-colors focus-visible:outline-none focus-visible:ring-2"
              aria-label={visible ? 'Hide password' : 'Show password'}
              aria-pressed={visible}
              tabIndex={-1}
            >
              {visible ? (
                <EyeOff className="size-4" aria-hidden />
              ) : (
                <Eye className="size-4" aria-hidden />
              )}
            </button>
          </div>
        )}
      </Field>

      {showStrength && value.length > 0 ? (
        <div className="flex items-center gap-3">
          <div className="flex h-1 flex-1 gap-1" aria-hidden>
            {[0, 1, 2, 3].map((index) => (
              <span
                key={index}
                className={cn(
                  'h-full flex-1 rounded-full transition-colors duration-300',
                  index <= strength.score ? STRENGTH_STYLES[strength.score] : 'bg-border',
                )}
              />
            ))}
          </div>
          <span className="text-muted-foreground text-xs tabular-nums" aria-live="polite">
            {strength.label}
          </span>
        </div>
      ) : null}
    </div>
  );
}
