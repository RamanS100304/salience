import 'server-only';

import type { CurrentUser } from '@salience/contracts';
import { cookies } from 'next/headers';

import { TIME_ZONE_COOKIE, resolveReaderZone } from '@/lib/time-zone';

/**
 * The reader's zone for a Server Component: the same answer the shell hands the
 * client components (`resolveReaderZone`), so every time on a page agrees.
 */
export async function readReaderTimeZone(user: CurrentUser): Promise<string> {
  const value = (await cookies()).get(TIME_ZONE_COOKIE)?.value;
  return resolveReaderZone(value, user.settings?.timezone);
}
