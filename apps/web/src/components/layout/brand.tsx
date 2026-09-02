import { Activity } from 'lucide-react';
import Link from 'next/link';

import { APP_NAME } from '@/lib/constants';
import { cn } from '@/lib/utils';

/**
 * The product mark.
 *
 * Extracted because it appears in four places — the auth shell, the sidebar,
 * the mobile drawer, and the marketing page — and a logo that is 7px in one of
 * them is the kind of detail that makes a product look assembled rather than
 * designed.
 */
export function Brand({
  href = '/dashboard',
  showName = true,
  className,
}: {
  href?: string;
  showName?: boolean;
  className?: string;
}) {
  return (
    <Link
      href={href}
      className={cn(
        'focus-visible:ring-ring/40 inline-flex items-center gap-2.5 rounded-lg text-sm font-medium tracking-tight focus-visible:outline-none focus-visible:ring-2',
        className,
      )}
    >
      <span className="border-border bg-surface-elevated flex size-8 shrink-0 items-center justify-center rounded-lg border">
        <Activity className="text-primary size-4" aria-hidden />
      </span>
      {showName ? <span>{APP_NAME}</span> : <span className="sr-only">{APP_NAME}</span>}
    </Link>
  );
}
