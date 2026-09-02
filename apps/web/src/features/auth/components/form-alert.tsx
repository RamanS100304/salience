import { AlertTriangle, CheckCircle2 } from 'lucide-react';

import { Alert, AlertDescription } from '@/components/ui/alert';
import type { FormState } from '@/features/auth/form-state';

/** Renders the form-level outcome, if there is one worth showing. */
export function FormAlert({ state }: { state: FormState }) {
  // A message that is purely field-level is already rendered next to its field;
  // repeating it at the top is noise.
  if (!state.message || state.status === 'idle') return null;

  const isSuccess = state.status === 'success';

  return (
    <Alert variant={isSuccess ? 'success' : 'destructive'}>
      {isSuccess ? <CheckCircle2 aria-hidden /> : <AlertTriangle aria-hidden />}
      <AlertDescription>{state.message}</AlertDescription>
    </Alert>
  );
}
