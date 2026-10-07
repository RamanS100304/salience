'use client';

import { useRouter } from 'next/navigation';
import { createContext, use, useCallback, useMemo, useTransition } from 'react';

import { cn } from '@/lib/utils';

/**
 * A change of range keeps the page's frame.
 *
 * Changing the range is a navigation (the range lives in the address, so a
 * view is linkable), and the Server Component re-renders with new figures. While
 * it does, the old charts stay where they are at reduced opacity: no skeleton
 * flash, no layout jump, and the controls stay usable. The filters and the
 * content share this one transition, so the dimming means exactly "the figures
 * below are being replaced".
 */

interface AnalyticsNavigation {
  pending: boolean;
  navigate: (href: string) => void;
}

const Context = createContext<AnalyticsNavigation | null>(null);

export function AnalyticsTransition({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [pending, startTransition] = useTransition();
  const navigate = useCallback(
    (href: string) => {
      startTransition(() => {
        router.push(href, { scroll: false });
      });
    },
    [router],
  );
  const value = useMemo(() => ({ pending, navigate }), [pending, navigate]);
  return <Context value={value}>{children}</Context>;
}

export function useAnalyticsNavigation(): AnalyticsNavigation {
  const value = use(Context);
  if (!value) throw new Error('useAnalyticsNavigation must be used inside <AnalyticsTransition>');
  return value;
}

/** The figures a range scopes. Dimmed, and marked busy, while new ones load. */
export function AnalyticsContent({
  children,
  className,
}: {
  children: React.ReactNode;
  className?: string;
}) {
  const { pending } = useAnalyticsNavigation();
  return (
    <div
      aria-busy={pending}
      className={cn(
        'space-y-6 transition-opacity duration-150',
        pending && 'pointer-events-none opacity-60',
        className,
      )}
    >
      {children}
    </div>
  );
}
