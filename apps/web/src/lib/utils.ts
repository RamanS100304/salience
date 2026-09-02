import { type ClassValue, clsx } from 'clsx';
import { twMerge } from 'tailwind-merge';

/**
 * Merge Tailwind classes with correct conflict resolution.
 *
 * `clsx` handles conditionals; `tailwind-merge` ensures a later class wins over
 * an earlier one in the same group, which plain string concatenation does not.
 */
export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}

/** Narrow an unknown caught value to an Error. */
export function toError(value: unknown): Error {
  return value instanceof Error ? value : new Error(String(value));
}

/**
 * Exhaustiveness guard.
 *
 * Call in the default branch of a switch over a union. If a new member is added
 * to the union, this stops compiling — which is how the emotion palette stays
 * complete as the vocabulary evolves.
 */
export function assertNever(value: never, message = 'Unhandled case'): never {
  throw new Error(`${message}: ${JSON.stringify(value)}`);
}
