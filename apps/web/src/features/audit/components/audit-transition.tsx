'use client';

import { useRouter } from 'next/navigation';
import { createContext, use, useCallback, useMemo, useTransition } from 'react';

import { cn } from '@/lib/utils';

import { type AuditState, auditHref } from '../params';

/**
 * A change to the audit view keeps the page's frame, as Search's does (M8,
 * ADR-060, ADR-074).
 *
 * Every control writes the address and the Server Component reads the trail
 * again. Meanwhile the old entries stay where they are, dimmed and marked
 * busy. No `<Suspense>` boundary and no `loading.tsx` (frontend invariant 20).
 * `push`, so Back returns to the view before.
 */

interface AuditNavigation {
  pending: boolean;
  go: (state: AuditState) => void;
}

const Context = createContext<AuditNavigation | null>(null);

export function AuditTransition({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [pending, startTransition] = useTransition();
  const go = useCallback(
    (state: AuditState) => {
      startTransition(() => {
        router.push(auditHref(state), { scroll: false });
      });
    },
    [router],
  );
  const value = useMemo(() => ({ pending, go }), [pending, go]);
  return <Context value={value}>{children}</Context>;
}

export function useAuditNavigation(): AuditNavigation {
  const value = use(Context);
  if (!value) throw new Error('useAuditNavigation must be used inside <AuditTransition>');
  return value;
}

/** The entries a view draws. Dimmed, and marked busy, while new ones load. */
export function AuditContent({ children }: { children: React.ReactNode }) {
  const { pending } = useAuditNavigation();
  return (
    <div
      aria-busy={pending}
      data-audit-pending={pending || undefined}
      className={cn(
        'space-y-4 transition-opacity duration-150',
        pending && 'pointer-events-none opacity-60',
      )}
    >
      {children}
    </div>
  );
}
