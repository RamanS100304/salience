import { ApiError } from '@/lib/api/problem';

/**
 * What a Server Action returns to the component that called it.
 *
 * The authentication forms in M1 use `useActionState` with a `FormState`, which
 * suits a full-page form posted as `FormData` and re-rendered on the server.
 * M3's forms are different in kind: they live inside dialogs, they are validated
 * on the client by react-hook-form before anything is sent, and the caller needs
 * the created row back so it can navigate to it. A discriminated result is the
 * shape that fits — the caller branches once, and TypeScript proves both
 * branches are handled.
 *
 * This lives outside every `'use server'` module on purpose: a file with that
 * directive may only export async functions, because each export becomes a
 * callable endpoint. A type or a helper in there is a build error.
 */

export type ActionResult<T> =
  | { ok: true; data: T }
  | {
      ok: false;
      /** Safe to show the user; comes from the API's Problem Details `detail`. */
      message: string;
      /** Keyed by form field, for `setError` on the client. */
      fieldErrors?: Record<string, string>;
      /** The API's stable error code, for branching — e.g. `SESSION_CLOSED`. */
      code?: string;
    };

/** A result carrying nothing but success, for deletes and lifecycle changes. */
export type ActionOutcome = ActionResult<null>;

/**
 * Turn a thrown error into a failure the form can render.
 *
 * Field paths are reduced to their last segment: the API reports `body.code`
 * and the form knows the field as `code`. The first message per field wins, so
 * a field with two violations shows one line rather than a stacked list.
 */
export function toActionFailure(error: unknown, fallback: string): ActionResult<never> {
  if (!(error instanceof ApiError)) {
    return { ok: false, message: fallback };
  }

  const fieldErrors: Record<string, string> = {};
  for (const detail of error.fieldErrors) {
    const field = detail.field.split('.').pop();
    if (field && !fieldErrors[field]) fieldErrors[field] = detail.message;
  }

  return {
    ok: false,
    message: error.detailOrMessage,
    fieldErrors: Object.keys(fieldErrors).length > 0 ? fieldErrors : undefined,
    code: error.code,
  };
}
