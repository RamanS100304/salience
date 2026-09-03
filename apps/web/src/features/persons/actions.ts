'use server';

import { revalidatePath } from 'next/cache';

import { endpoints } from '@/lib/api/endpoints';
import { serverFetch } from '@/lib/api/server';
import { type ActionOutcome, type ActionResult, toActionFailure } from '@/lib/forms/action-result';
import type { Person } from '@/types/api';

import {
  type PersonFormValues,
  type PreservedAttributes,
  personFormSchema,
  toPersonCreate,
  toPersonUpdate,
} from './schemas';

/**
 * Person mutations.
 *
 * Server Actions rather than client calls through the proxy, for the reason
 * §8.1 gives: a mutation that ends in `revalidatePath` leaves the server as the
 * source of truth, and the list re-renders from the API rather than from a
 * client cache that has to be kept in step by hand.
 *
 * Every action re-validates its input. A Server Action is a public endpoint —
 * the client-side schema is a convenience for the person typing, never a
 * control — and the API validates a third time behind both of them.
 */

/**
 * Validate a submission on the server side of the boundary.
 *
 * Returns the parsed values, or the failure to hand straight back to the form.
 */
function parse(values: PersonFormValues) {
  const parsed = personFormSchema.safeParse(values);
  if (parsed.success) return { ok: true as const, values: parsed.data };

  const fieldErrors: Record<string, string> = {};
  for (const issue of parsed.error.issues) {
    const field = String(issue.path[0] ?? '');
    if (field && !fieldErrors[field]) fieldErrors[field] = issue.message;
  }
  return {
    ok: false as const,
    failure: {
      ok: false as const,
      message: 'Check the highlighted fields.',
      fieldErrors,
      code: 'VALIDATION_ERROR',
    },
  };
}

export async function createPersonAction(values: PersonFormValues): Promise<ActionResult<Person>> {
  const parsed = parse(values);
  if (!parsed.ok) return parsed.failure;

  try {
    const person = await serverFetch<Person>(endpoints.persons.create(), {
      method: 'POST',
      json: toPersonCreate(parsed.values),
    });
    revalidatePath('/persons');
    return { ok: true, data: person };
  } catch (error) {
    return toActionFailure(error, 'The subject could not be created.');
  }
}

export async function updatePersonAction(
  personId: string,
  values: PersonFormValues,
  preservedAttributes: PreservedAttributes = {},
): Promise<ActionResult<Person>> {
  const parsed = parse(values);
  if (!parsed.ok) return parsed.failure;

  try {
    const person = await serverFetch<Person>(endpoints.persons.detail(personId), {
      method: 'PATCH',
      json: toPersonUpdate(parsed.values, preservedAttributes),
    });
    revalidatePath('/persons');
    revalidatePath(`/persons/${personId}`);
    return { ok: true, data: person };
  } catch (error) {
    return toActionFailure(error, 'The subject could not be updated.');
  }
}

/**
 * Soft delete.
 *
 * The row keeps its history and its audit trail, and the pseudonym becomes
 * reusable — `persons(owner_id, code)` is unique only where `deleted_at IS
 * NULL`, so deleting "Person A" gives the name back (ADR-028). The copy in the
 * confirmation dialog says so, because a user who believes a delete is
 * permanent will not use it.
 */
export async function deletePersonAction(personId: string): Promise<ActionOutcome> {
  try {
    await serverFetch<void>(endpoints.persons.detail(personId), { method: 'DELETE' });
    revalidatePath('/persons');
    revalidatePath(`/persons/${personId}`);
    return { ok: true, data: null };
  } catch (error) {
    return toActionFailure(error, 'The subject could not be deleted.');
  }
}
