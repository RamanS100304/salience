import { UsersRound } from 'lucide-react';
import type { Metadata } from 'next';

import { ModulePlaceholder } from '@/components/shared/module-placeholder';

export const metadata: Metadata = { title: 'People' };

export default function PersonsPage() {
  return (
    <ModulePlaceholder
      title="People"
      module="Module 3"
      icon={UsersRound}
      description="Pseudonymous subjects, their conversation sessions, and every message in them."
      delivers={[
        'Create, edit and soft-delete people — identified by a code such as “Person A”, with no name, email or contact field anywhere in the schema.',
        'Conversation sessions per person, with channel, status, and a denormalised message count.',
        'A message composer and a transcript importer accepting pasted text, CSV and JSON.',
        'Optimistic updates and a full set of loading, empty and error states on every list.',
      ]}
    />
  );
}
