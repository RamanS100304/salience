'use server';

import { revalidatePath } from 'next/cache';
import { redirect } from 'next/navigation';

import type { AcceptedResponse, LoginResponse, UserPublic } from '@salience/contracts';

import { endpoints } from '@/lib/api/endpoints';
import { ApiError } from '@/lib/api/problem';
import { serverFetch } from '@/lib/api/server';
import { clearSession, getRefreshToken, writeSession } from '@/lib/auth/session';
import { type FormState } from '@/features/auth/form-state';
import {
  forgotPasswordSchema,
  loginSchema,
  resetPasswordSchema,
  signupSchema,
} from '@/features/auth/schemas';

/**
 * Server Actions for every authentication mutation.
 *
 * These are the BFF (ADR-002): they are the only code permitted to write a
 * session cookie, and the only code that ever sees a token. The browser posts a
 * form; nothing sensitive crosses back.
 *
 * Using actions rather than route handlers also means the forms work before
 * JavaScript loads, and Next's built-in Origin check gives CSRF protection
 * without a token dance.
 */

/**
 * Collect the non-secret fields of a submission, to re-render the form with.
 *
 * Anything named like a credential is dropped rather than filtered by an
 * allow-list, so a future field cannot be echoed back by omission.
 */
function echoableValues(formData: FormData): Record<string, string> {
  const values: Record<string, string> = {};
  for (const [key, value] of formData.entries()) {
    if (typeof value !== 'string') continue;
    if (/password|token|secret/i.test(key)) continue;
    values[key] = value;
  }
  return values;
}

/** Turn a Problem Details document into per-field messages the form can show. */
function toFormState(error: unknown, fallback: string, values?: Record<string, string>): FormState {
  if (!(error instanceof ApiError)) {
    return { status: 'error', message: fallback, values };
  }

  const fieldErrors: Record<string, string> = {};
  for (const detail of error.fieldErrors) {
    // The API reports "body.email"; the form knows the field as "email".
    const field = detail.field.split('.').pop();
    if (field && !fieldErrors[field]) fieldErrors[field] = detail.message;
  }

  return {
    status: 'error',
    message: error.detailOrMessage,
    fieldErrors: Object.keys(fieldErrors).length > 0 ? fieldErrors : undefined,
    values,
  };
}

function zodErrors(issues: { path: PropertyKey[]; message: string }[]): Record<string, string> {
  const fieldErrors: Record<string, string> = {};
  for (const issue of issues) {
    const field = String(issue.path[0] ?? '');
    if (field && !fieldErrors[field]) fieldErrors[field] = issue.message;
  }
  return fieldErrors;
}

/** Only same-origin, absolute-path redirects, so `?next=` cannot be weaponised. */
function safeRedirectTarget(candidate: FormDataEntryValue | null): string {
  const value = typeof candidate === 'string' ? candidate : '';
  return value.startsWith('/') && !value.startsWith('//') ? value : '/account';
}

// ------------------------------------------------------------------- login --
export async function loginAction(_previous: FormState, formData: FormData): Promise<FormState> {
  const values = echoableValues(formData);
  const parsed = loginSchema.safeParse({
    email: formData.get('email'),
    password: formData.get('password'),
    remember_me: formData.get('remember_me') === 'on',
  });

  if (!parsed.success) {
    return { status: 'error', fieldErrors: zodErrors(parsed.error.issues), values };
  }

  try {
    const response = await serverFetch<LoginResponse>(endpoints.auth.login(), {
      method: 'POST',
      json: parsed.data,
      anonymous: true,
    });
    await writeSession(response, { rememberMe: parsed.data.remember_me });
  } catch (error) {
    return toFormState(error, 'Could not sign you in. Please try again.', values);
  }

  // Outside the try: redirect() signals by throwing, and catching it here would
  // turn a successful sign-in into an error message.
  redirect(safeRedirectTarget(formData.get('next')));
}

// ------------------------------------------------------------------ signup --
export async function signupAction(_previous: FormState, formData: FormData): Promise<FormState> {
  const values = echoableValues(formData);
  const parsed = signupSchema.safeParse({
    full_name: formData.get('full_name'),
    email: formData.get('email'),
    password: formData.get('password'),
  });

  if (!parsed.success) {
    return { status: 'error', fieldErrors: zodErrors(parsed.error.issues), values };
  }

  try {
    await serverFetch<UserPublic>(endpoints.auth.register(), {
      method: 'POST',
      json: parsed.data,
      anonymous: true,
    });

    // Sign in immediately: making someone type the password they just chose is
    // friction with no security benefit.
    const session = await serverFetch<LoginResponse>(endpoints.auth.login(), {
      method: 'POST',
      json: { email: parsed.data.email, password: parsed.data.password },
      anonymous: true,
    });
    await writeSession(session);
  } catch (error) {
    return toFormState(error, 'Could not create your account. Please try again.', values);
  }

  redirect('/account');
}

// --------------------------------------------------------- password reset --
export async function forgotPasswordAction(
  _previous: FormState,
  formData: FormData,
): Promise<FormState> {
  const values = echoableValues(formData);
  const parsed = forgotPasswordSchema.safeParse({ email: formData.get('email') });

  if (!parsed.success) {
    return { status: 'error', fieldErrors: zodErrors(parsed.error.issues), values };
  }

  try {
    const response = await serverFetch<AcceptedResponse>(endpoints.auth.forgotPassword(), {
      method: 'POST',
      json: parsed.data,
      anonymous: true,
      acceptStatuses: [202],
    });
    // Identical outcome whether or not the address exists — the endpoint must
    // not become a way to discover who has an account.
    return { status: 'success', message: response.detail };
  } catch (error) {
    return toFormState(error, 'Could not send the reset link. Please try again.', values);
  }
}

export async function resetPasswordAction(
  _previous: FormState,
  formData: FormData,
): Promise<FormState> {
  const values = echoableValues(formData);
  const parsed = resetPasswordSchema.safeParse({
    token: formData.get('token'),
    new_password: formData.get('new_password'),
  });

  if (!parsed.success) {
    return { status: 'error', fieldErrors: zodErrors(parsed.error.issues), values };
  }

  try {
    await serverFetch<void>(endpoints.auth.resetPassword(), {
      method: 'POST',
      json: parsed.data,
      anonymous: true,
    });
    // Resetting revokes every session, so there is nothing to sign in with here.
    await clearSession();
  } catch (error) {
    return toFormState(error, 'Could not reset your password. Please try again.', values);
  }

  redirect('/login?reset=1');
}

// ------------------------------------------------------------------ logout --
export async function logoutAction(formData?: FormData): Promise<never> {
  const refreshToken = await getRefreshToken();
  const allSessions = formData?.get('all_sessions') === 'on';

  try {
    await serverFetch<void>(endpoints.auth.logout(), {
      method: 'POST',
      json: { refresh_token: refreshToken, all_sessions: allSessions },
    });
  } catch {
    // Signing out must always succeed locally. If the API cannot be reached the
    // cookies still go, and the refresh token expires on its own.
  }

  await clearSession();
  redirect('/login');
}

// ---------------------------------------------------------------- sessions --
export async function revokeSessionAction(formData: FormData): Promise<void> {
  const sessionId = formData.get('session_id');
  if (typeof sessionId !== 'string' || sessionId.length === 0) return;

  await serverFetch<void>(endpoints.auth.session(sessionId), { method: 'DELETE' });
  revalidatePath('/account');
}
