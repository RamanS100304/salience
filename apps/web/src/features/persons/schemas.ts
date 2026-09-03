import { z } from 'zod';

import type { AgeBand, Person, PersonCreate, PersonSort, PersonUpdate } from '@/types/api';
import type { SortState } from '@/types/domain';

/**
 * Client-side validation for the person forms.
 *
 * These mirror `apps/api/app/schemas/person.py` — the same bounds, the same
 * trimming — and for the same reason M1's do: it is a convenience that turns a
 * round trip into an instant message. The server validates independently and is
 * the only thing that decides.
 *
 * What is *absent* here is as deliberate as what is present. There is no name,
 * no email, no date of birth. Subjects are pseudonymous by schema (ADR-008), and
 * a form that offered a name field would invite someone to type one into the
 * description.
 */

export const MAX_PERSON_CODE_LENGTH = 64;
export const MAX_PERSON_DESCRIPTION_LENGTH = 2000;

/**
 * The sentinel for "not recorded" in a nullable select.
 *
 * Radix reserves the empty string to mean "no selection", so a nullable enum
 * cannot use `''` as the value of its own option — the control would render as
 * a placeholder rather than as a chosen answer, and the user could never tell
 * whether they had answered it.
 */
export const NONE_VALUE = '__none__';

export const AGE_BANDS: readonly AgeBand[] = [
  'UNDER_18',
  'AGE_18_24',
  'AGE_25_34',
  'AGE_35_44',
  'AGE_45_54',
  'AGE_55_64',
  'AGE_65_PLUS',
];

/** En dashes rather than hyphens: these are ranges, not compound words. */
export const AGE_BAND_LABELS: Record<AgeBand, string> = {
  UNDER_18: 'Under 18',
  AGE_18_24: '18–24',
  AGE_25_34: '25–34',
  AGE_35_44: '35–44',
  AGE_45_54: '45–54',
  AGE_55_64: '55–64',
  AGE_65_PLUS: '65 and over',
};

export function formatAgeBand(band: AgeBand | null | undefined): string {
  return band ? AGE_BAND_LABELS[band] : 'Not recorded';
}

/**
 * One row of the attributes editor.
 *
 * `attributes` is open-ended JSON on the API. The form offers key–value pairs
 * rather than a JSON textarea, which is a deliberate narrowing: a researcher
 * recording `cohort: control` should not have to produce valid JSON, and a
 * textarea that rejects a trailing comma is a worse experience than a control
 * that cannot express one.
 *
 * The editor therefore handles **string values only**. A richer value written
 * through the API directly — a number, a nested object — is not shown as an
 * editable row and is not lost either: `fromPerson` sets it aside and
 * `toPersonUpdate` merges it back untouched. Silently rewriting someone's
 * structured research metadata into the string `"42"` because they renamed a
 * different attribute is the kind of data loss that is never noticed until the
 * analysis is wrong.
 */
const attributeEntrySchema = z.object({
  key: z.string().trim().max(64, 'Keep the name under 64 characters.'),
  value: z.string().max(500, 'Keep the value under 500 characters.'),
});

export const personFormSchema = z.object({
  code: z
    .string()
    .trim()
    .min(1, 'Give the subject a pseudonym, such as “Person A”.')
    .max(MAX_PERSON_CODE_LENGTH, `Keep the code under ${MAX_PERSON_CODE_LENGTH} characters.`),
  description: z
    .string()
    .trim()
    .max(MAX_PERSON_DESCRIPTION_LENGTH, 'That description is too long.')
    .default(''),
  ageBand: z
    .union([
      z.enum([
        'UNDER_18',
        'AGE_18_24',
        'AGE_25_34',
        'AGE_35_44',
        'AGE_45_54',
        'AGE_55_64',
        'AGE_65_PLUS',
      ]),
      z.literal(NONE_VALUE),
    ])
    .default(NONE_VALUE),
  attributes: z
    .array(attributeEntrySchema)
    .max(50, 'That is more attributes than this form is meant to hold.')
    .default([])
    .superRefine((entries, ctx) => {
      const seen = new Set<string>();
      entries.forEach((entry, index) => {
        if (entry.key === '' && entry.value !== '') {
          ctx.addIssue({
            code: z.ZodIssueCode.custom,
            message: 'Name this attribute, or clear its value.',
            path: [index, 'key'],
          });
          return;
        }
        if (entry.key === '') return;
        if (seen.has(entry.key)) {
          ctx.addIssue({
            code: z.ZodIssueCode.custom,
            message: 'That attribute is already listed.',
            path: [index, 'key'],
          });
        }
        seen.add(entry.key);
      });
    }),
});

export type PersonFormValues = z.infer<typeof personFormSchema>;

export const emptyPersonForm: PersonFormValues = {
  code: '',
  description: '',
  ageBand: NONE_VALUE,
  attributes: [],
};

/**
 * Attributes the editor cannot represent, kept aside so a save does not drop
 * them. Produced by `fromPerson`, handed straight back to the payload builders.
 */
export type PreservedAttributes = Record<string, unknown>;

/** Drop blank rows and collapse the editor's pairs into the API's object. */
function toAttributes(
  entries: PersonFormValues['attributes'],
  preserved: PreservedAttributes,
): Record<string, unknown> {
  const attributes: Record<string, unknown> = { ...preserved };
  for (const entry of entries) {
    if (entry.key === '') continue;
    attributes[entry.key] = entry.value;
  }
  return attributes;
}

export function toPersonCreate(values: PersonFormValues): PersonCreate {
  return {
    code: values.code,
    description: values.description === '' ? null : values.description,
    age_band: values.ageBand === NONE_VALUE ? null : values.ageBand,
    attributes: toAttributes(values.attributes, {}),
  };
}

/**
 * The update payload.
 *
 * Every field is sent, and that is correct rather than lazy: the API applies
 * `model_dump(exclude_unset=True)`, so a field that is *present and null* is
 * cleared while an *absent* field is left alone. Clearing a description is
 * something the form has to be able to express, and sending the whole form is
 * how it expresses it. `code` is the one field never sent as null — it is the
 * subject's only identifier, and the column is not nullable.
 */
export function toPersonUpdate(
  values: PersonFormValues,
  preserved: PreservedAttributes = {},
): PersonUpdate {
  return {
    code: values.code,
    description: values.description === '' ? null : values.description,
    age_band: values.ageBand === NONE_VALUE ? null : values.ageBand,
    attributes: toAttributes(values.attributes, preserved),
  };
}

/**
 * Fill the form from an existing subject.
 *
 * Returns the preserved attributes alongside the values rather than hiding them
 * in the form state, so the two can never fall out of step: whatever comes out
 * of here is what has to go back into `toPersonUpdate`.
 */
export function fromPerson(person: Person): {
  values: PersonFormValues;
  preservedAttributes: PreservedAttributes;
} {
  const entries: PersonFormValues['attributes'] = [];
  const preservedAttributes: PreservedAttributes = {};

  for (const [key, value] of Object.entries(person.attributes ?? {})) {
    if (typeof value === 'string') entries.push({ key, value });
    else preservedAttributes[key] = value;
  }

  return {
    values: {
      code: person.code,
      description: person.description ?? '',
      ageBand: person.age_band ?? NONE_VALUE,
      attributes: entries,
    },
    preservedAttributes,
  };
}

// ------------------------------------------------------------- list state --

export const PERSON_SORT_FIELDS: readonly PersonSort[] = ['code', 'created_at', 'updated_at'];

/** Newest first, which is what someone who just created a subject expects. */
export const DEFAULT_PERSON_SORT: SortState<PersonSort> = {
  field: 'created_at',
  direction: 'desc',
};

/**
 * Narrow a sort read out of the URL to something the API will accept.
 *
 * A URL is user input. `?sort=password_hash` must produce the default ordering,
 * not a 422 and not a column the endpoint never meant to expose — the API keeps
 * its own lookup table for the same reason (ADR, M3 §3).
 */
export function toPersonSort(sort: SortState | null): SortState<PersonSort> {
  if (!sort) return DEFAULT_PERSON_SORT;
  const field = PERSON_SORT_FIELDS.find((candidate) => candidate === sort.field);
  return field ? { field, direction: sort.direction } : DEFAULT_PERSON_SORT;
}
