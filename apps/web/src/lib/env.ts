import { z } from 'zod';

/**
 * Environment validation.
 *
 * Next.js inlines `process.env.NEXT_PUBLIC_*` at build time and leaves
 * everything else server-only. Both halves are validated here so a missing or
 * malformed variable fails the build rather than producing a page that renders
 * `undefined` into a fetch URL.
 *
 * The two schemas are parsed separately because the server half must never be
 * evaluated in a client bundle — referencing a server variable from a client
 * component would otherwise silently yield `undefined` in the browser.
 */

const clientSchema = z.object({
  NEXT_PUBLIC_APP_NAME: z.string().min(1).default('Salience'),
  NEXT_PUBLIC_APP_URL: z.string().url().default('http://localhost:3000'),

  /**
   * How long one call to the API may take before it is abandoned.
   *
   * Public because there is one such number and it has to reach three places:
   * `lib/api/server.ts`, the BFF proxy, and `lib/api/client.ts`. Three
   * hard-coded constants that must agree is how one of them ends up firing
   * first and blaming the wrong layer.
   *
   * It is configuration rather than a constant because the right value depends
   * on where the database is. Every API call that touches data is at least one
   * remote round trip (ADR-014), and a Neon project a continent away turns a
   * page that takes 700 ms into one that takes twenty seconds — at which point a
   * 15-second ceiling stops being a safety net and becomes the bug. Raise it to
   * keep working while the database moves closer; do not raise it as the fix.
   */
  NEXT_PUBLIC_API_TIMEOUT_MS: z.coerce.number().int().min(1_000).max(120_000).default(15_000),
});

const serverSchema = z.object({
  API_INTERNAL_URL: z.string().url(),
  COOKIE_DOMAIN: z.string().optional(),
  NODE_ENV: z.enum(['development', 'test', 'production']).default('development'),
});

function format(error: z.ZodError): string {
  return error.issues.map((issue) => `  ${issue.path.join('.')}: ${issue.message}`).join('\n');
}

/** Public configuration. Safe to read from anywhere, including the browser. */
export const clientEnv = (() => {
  const parsed = clientSchema.safeParse({
    // Referenced explicitly, not spread: Next only inlines literal accesses.
    NEXT_PUBLIC_APP_NAME: process.env.NEXT_PUBLIC_APP_NAME,
    NEXT_PUBLIC_APP_URL: process.env.NEXT_PUBLIC_APP_URL,
    NEXT_PUBLIC_API_TIMEOUT_MS: process.env.NEXT_PUBLIC_API_TIMEOUT_MS,
  });

  if (!parsed.success) {
    throw new Error(`Invalid public environment variables:\n${format(parsed.error)}`);
  }
  return parsed.data;
})();

let cachedServerEnv: z.infer<typeof serverSchema> | null = null;

/**
 * Server-only configuration.
 *
 * A function rather than a constant so the check runs on first use on the
 * server, and so importing this module from a client component is harmless
 * until someone actually calls it — at which point the error names the mistake.
 */
export function serverEnv(): z.infer<typeof serverSchema> {
  if (typeof window !== 'undefined') {
    throw new Error(
      'serverEnv() was called in the browser. Server configuration must stay on the server; ' +
        'use clientEnv for anything the UI needs.',
    );
  }
  if (cachedServerEnv) return cachedServerEnv;

  const parsed = serverSchema.safeParse({
    API_INTERNAL_URL: process.env.API_INTERNAL_URL,
    COOKIE_DOMAIN: process.env.COOKIE_DOMAIN,
    NODE_ENV: process.env.NODE_ENV,
  });

  if (!parsed.success) {
    throw new Error(
      `Invalid server environment variables:\n${format(parsed.error)}\n` +
        'Copy apps/web/.env.example to apps/web/.env.local and fill it in.',
    );
  }

  cachedServerEnv = parsed.data;
  return cachedServerEnv;
}
