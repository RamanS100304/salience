import type * as React from 'react';

import { Label } from '@/components/ui/label';
import { cn } from '@/lib/utils';

export interface FieldRenderProps {
  id: string;
  name: string;
  'aria-invalid'?: true;
  'aria-describedby'?: string;
}

interface FieldProps {
  name: string;
  label: string;
  error?: string;
  hint?: string;
  className?: string;
  /**
   * Receives the identity and accessibility props, and must spread them onto
   * the actual control.
   *
   * A render prop rather than `cloneElement`, because cloning applies props to
   * whatever element it is handed — and when that element is a positioning
   * wrapper rather than the input, the field silently loses its `name` and the
   * form submits without it. That failure is invisible in a type check and in a
   * unit test; it only shows up in a browser. An explicit contract cannot fail
   * that way.
   */
  children: (props: FieldRenderProps) => React.ReactNode;
}

/**
 * Label, control, hint and error as one unit.
 *
 * Lived in `features/auth/components` until M3b, when the person and session
 * forms needed it too. Moved rather than copied: two near-identical field
 * components are how a product ends up accessible on some forms and not others,
 * which is the exact failure this component exists to prevent.
 *
 * Wiring `aria-describedby` and `aria-invalid` by hand on every input is how a
 * form ends up accessible on three fields out of five. Doing it once here means
 * every field in the product announces its error to a screen reader.
 */
export function Field({ name, label, error, hint, className, children }: FieldProps) {
  const errorId = `${name}-error`;
  const hintId = `${name}-hint`;
  const describedBy = [error ? errorId : null, hint ? hintId : null].filter(Boolean).join(' ');

  return (
    <div className={cn('space-y-2', className)}>
      <Label htmlFor={name}>{label}</Label>

      {children({
        id: name,
        name,
        'aria-invalid': error ? true : undefined,
        'aria-describedby': describedBy || undefined,
      })}

      {hint ? (
        <p id={hintId} className="text-muted-foreground text-xs">
          {hint}
        </p>
      ) : null}
      {error ? (
        <p id={errorId} className="text-destructive text-xs">
          {error}
        </p>
      ) : null}
    </div>
  );
}
