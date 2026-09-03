/**
 * The bridge between an ISO instant and what `<input type="datetime-local">`
 * speaks.
 *
 * A datetime-local control has no timezone: it produces and consumes
 * `YYYY-MM-DDTHH:mm` in whatever zone the browser is in. The API stores instants.
 * Converting between the two is three lines that are wrong in a subtly
 * different way each time they are written inline, and the failure mode is a
 * conversation dated an hour off — which in a platform whose analytics bucket on
 * `sent_at` is a wrong answer rather than a cosmetic bug.
 *
 * Both directions go through the platform's own `Date`, so the conversion uses
 * the same zone the user is looking at. There is deliberately no locale
 * formatting here: display formatting lives in `lib/format.ts`, and this file is
 * only about form values.
 */

function pad(value: number): string {
  return String(value).padStart(2, '0');
}

/** ISO instant → the local `YYYY-MM-DDTHH:mm` a datetime-local input wants. */
export function toLocalInputValue(iso: string | null | undefined): string {
  if (!iso) return '';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';

  return (
    `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}` +
    `T${pad(date.getHours())}:${pad(date.getMinutes())}`
  );
}

/** Local `YYYY-MM-DDTHH:mm` → an ISO instant, or `null` if the field is empty. */
export function fromLocalInputValue(value: string | null | undefined): string | null {
  if (!value) return null;
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? null : date.toISOString();
}

/** Whether a datetime-local value parses. Used by the form schemas. */
export function isValidLocalInputValue(value: string): boolean {
  return value === '' || !Number.isNaN(new Date(value).getTime());
}

/** The current instant as a datetime-local value, for a form's default. */
export function nowAsLocalInputValue(): string {
  return toLocalInputValue(new Date().toISOString());
}
