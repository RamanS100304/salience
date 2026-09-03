import { z } from 'zod';

/**
 * Client-side validation.
 *
 * These mirror the Pydantic rules in `apps/api/app/schemas/auth.py`, and follow
 * the same NIST SP 800-63B reasoning: length and a blocklist, no composition
 * rules. Requiring a digit and a symbol pushes people towards `Password1!`,
 * which is both harder to remember and easier to guess than a long passphrase.
 *
 * This is a convenience, never a control. The server validates independently and
 * is the only thing standing between a request and the database.
 */

export const MIN_PASSWORD_LENGTH = 12;
export const MAX_PASSWORD_LENGTH = 128;
const MIN_DISTINCT_CHARACTERS = 5;

/** Kept in step with `_BLOCKED_PASSWORDS` on the API. */
const BLOCKED_PASSWORDS = new Set([
  'password1234',
  'passwordpassword',
  '123456789012',
  'qwertyuiop123',
  'iloveyou1234',
  'administrator',
  'letmeinplease',
  'welcome123456',
  'salience12345',
  'changeme1234',
]);

export const emailSchema = z
  .string()
  .trim()
  .min(1, 'Enter your email address.')
  .email('That does not look like an email address.');

export const passwordSchema = z
  .string()
  .min(MIN_PASSWORD_LENGTH, `Use at least ${MIN_PASSWORD_LENGTH} characters.`)
  .max(MAX_PASSWORD_LENGTH, `Keep it under ${MAX_PASSWORD_LENGTH} characters.`)
  .refine((value) => value.trim() === value, 'Remove the leading or trailing space.')
  .refine(
    (value) => !BLOCKED_PASSWORDS.has(value.toLowerCase()),
    'That password is too common. Choose something less predictable.',
  )
  .refine(
    (value) => new Set(value).size >= MIN_DISTINCT_CHARACTERS,
    'That is a repeating pattern rather than a passphrase.',
  );

export const loginSchema = z.object({
  email: emailSchema,
  password: z.string().min(1, 'Enter your password.'),
  remember_me: z.boolean().default(false),
});

export const signupSchema = z
  .object({
    full_name: z.string().trim().min(1, 'Enter your name.').max(120, 'That name is too long.'),
    email: emailSchema,
    password: passwordSchema,
  })
  .refine(
    ({ email, password }) => {
      const localPart = email.split('@')[0]?.toLowerCase() ?? '';
      return localPart.length < 4 || !password.toLowerCase().includes(localPart);
    },
    { message: 'Your password must not contain your email address.', path: ['password'] },
  );

export const forgotPasswordSchema = z.object({ email: emailSchema });

export const resetPasswordSchema = z.object({
  token: z.string().min(1, 'This reset link is incomplete.'),
  new_password: passwordSchema,
});

export type LoginValues = z.infer<typeof loginSchema>;
export type SignupValues = z.infer<typeof signupSchema>;
export type ForgotPasswordValues = z.infer<typeof forgotPasswordSchema>;
export type ResetPasswordValues = z.infer<typeof resetPasswordSchema>;

/**
 * A rough passphrase strength signal for the signup meter.
 *
 * Deliberately length-dominant, because length is what actually resists an
 * offline attack. It informs; it never blocks — the schema above decides.
 */
export function passwordStrength(password: string): { score: 0 | 1 | 2 | 3; label: string } {
  if (password.length === 0) return { score: 0, label: 'Enter a passphrase' };
  const distinct = new Set(password).size;

  if (password.length < MIN_PASSWORD_LENGTH) return { score: 0, label: 'Too short' };
  if (password.length < 16 || distinct < 8) return { score: 1, label: 'Acceptable' };
  if (password.length < 20) return { score: 2, label: 'Strong' };
  return { score: 3, label: 'Excellent' };
}
