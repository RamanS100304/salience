/**
 * Retry tokens for idempotent creates.
 *
 * `POST /sessions/{id}/messages` accepts an `Idempotency-Key`, unique within the
 * conversation, and replaying one returns the message the first request created
 * with a 200 instead of appending a duplicate turn (ADR-027).
 *
 * That is what makes an optimistic composer safe. Without a key, a request that
 * times out leaves the client with no way to distinguish "it never arrived" from
 * "it arrived and the response was lost" — and retrying the second case posts
 * the same sentence into a transcript twice, which in a research dataset is a
 * silent corruption rather than a visible bug.
 *
 * **Generate one per user intent, never per attempt.** A key minted inside a
 * retry loop makes every retry a fresh create and defeats the mechanism
 * entirely. The composer mints one when the user submits; the importer mints one
 * per chunk.
 */

/** A key that is unique per submission and comfortably under the 128-char cap. */
export function newIdempotencyKey(): string {
  const globalCrypto = globalThis.crypto;

  if (typeof globalCrypto?.randomUUID === 'function') {
    return globalCrypto.randomUUID();
  }

  // `crypto.randomUUID` is unavailable outside a secure context, which includes
  // a plain-HTTP LAN address — exactly how this application gets demonstrated
  // from a phone. Falling back keeps the composer safe to retry there too.
  if (typeof globalCrypto?.getRandomValues === 'function') {
    const bytes = globalCrypto.getRandomValues(new Uint8Array(16));
    return Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('');
  }

  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
}
