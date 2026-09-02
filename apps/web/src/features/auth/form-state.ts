/**
 * The shape a Server Action returns to its form.
 *
 * Lives outside `actions.ts` because a `'use server'` module may only export
 * async functions — every export becomes a callable server endpoint, so a
 * constant or a type in there is a build error. Keeping them here also means a
 * client component can import the shape without pulling in the actions.
 */

export interface FormState {
  status: 'idle' | 'error' | 'success';
  message?: string;
  /** Keyed by field name, so a form can render errors inline. */
  fieldErrors?: Record<string, string>;
  /**
   * What the user typed, echoed back so a rejected form can be re-rendered
   * with their input intact.
   *
   * React resets an uncontrolled form once its action completes, so without
   * this a single validation error clears every field and the user retypes
   * their name and address to fix a password. **Passwords are never echoed** —
   * they do not travel back over the wire, and the user retypes them.
   */
  values?: Record<string, string>;
}

export const initialFormState: FormState = { status: 'idle' };
