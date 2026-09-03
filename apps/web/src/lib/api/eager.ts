/**
 * Start a request now; decide what to do about it later.
 *
 * A Server Component that awaits its permission guard before starting its data
 * fetch pays for both round trips in sequence. On a managed database (ADR-014)
 * every one of those round trips is remote, so three sequential fetches are
 * three times the latency — and the conversation page needs four.
 *
 * `Promise.all` is the usual answer and is the right one where every call is
 * unconditional. It is the wrong one in front of a guard: a rejected promise
 * that nobody awaits — because the guard refused first and called `notFound()` —
 * becomes an unhandled rejection, which Node reports as a process-level error
 * and future versions treat as fatal.
 *
 * This captures the outcome the moment it settles, so nothing is ever left
 * floating, and re-raises it only when the caller actually asks:
 *
 * ```ts
 * const person = eager(getPerson(personId));
 * const user = await requirePermission('person:read_own');   // may refuse
 * const subject = await person();                            // rethrows here
 * ```
 *
 * The request is in flight while the guard resolves, and the error surfaces at
 * the point the code reads as if it were thrown — which is what keeps the
 * try/catch around it meaningful.
 */
export function eager<T>(promise: Promise<T>): () => Promise<T> {
  const settled = promise.then(
    (value): (() => T) =>
      () =>
        value,
    (error: unknown): (() => T) =>
      () => {
        throw error;
      },
  );

  return async () => (await settled)();
}
