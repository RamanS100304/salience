import { ScrollText } from 'lucide-react';
import type { Metadata } from 'next';

import { ModulePlaceholder } from '@/components/shared/module-placeholder';
import { requirePermission } from '@/features/auth/queries';

export const metadata: Metadata = { title: 'Audit log' };

export default async function AuditLogPage() {
  // Hiding the navigation entry is not protection; the route asserts
  // the same capability the sidebar filters on.
  await requirePermission('audit:read');

  return (
    <ModulePlaceholder
      title="Audit log"
      module="Module 9"
      icon={ScrollText}
      description="Every mutation in the system, attributable to an actor and a moment."
      delivers={[
        'A filterable trail by actor, action, entity and date range.',
        'Authentication events already being recorded since Module 1 — including detected refresh-token reuse.',
        'The before-and-after of each change, stored as JSON on the log row.',
      ]}
    />
  );
}
