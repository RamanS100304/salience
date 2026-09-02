import { Users } from 'lucide-react';
import type { Metadata } from 'next';

import { ModulePlaceholder } from '@/components/shared/module-placeholder';
import { requirePermission } from '@/features/auth/queries';

export const metadata: Metadata = { title: 'Users' };

export default async function UsersPage() {
  // Hiding the navigation entry is not protection; the route asserts
  // the same capability the sidebar filters on.
  await requirePermission('user:manage');

  return (
    <ModulePlaceholder
      title="Users"
      module="Module 9"
      icon={Users}
      description="Accounts, roles, and the access each one grants."
      delivers={[
        'A sortable, filterable table of every account with its role and last sign-in.',
        'Role changes and account deactivation, each written to the audit trail.',
        'The permission matrix as the API resolves it, so what an operator sees matches what the API enforces.',
      ]}
    />
  );
}
