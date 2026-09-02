import { FileText } from 'lucide-react';
import type { Metadata } from 'next';

import { ModulePlaceholder } from '@/components/shared/module-placeholder';
import { requirePermission } from '@/features/auth/queries';

export const metadata: Metadata = { title: 'Reports' };

export default async function ReportsPage() {
  // Hiding the navigation entry is not protection; the route asserts
  // the same capability the sidebar filters on.
  await requirePermission('report:generate');

  return (
    <ModulePlaceholder
      title="Reports"
      module="Module 7"
      icon={FileText}
      description="Downloadable PDF reports covering a session, a person, or the whole workspace."
      delivers={[
        'Request a report and watch its status move from pending to ready, using the same lifecycle the predictions use.',
        'A generated PDF containing the conversation log, every prediction with its confidence, the explainability highlights, reviewer notes and the computed metrics.',
        'The model version and the decision-support disclaimer on the cover — what makes a report defensible six months later.',
        'A report history with download links, scoped to the person who requested them.',
      ]}
    />
  );
}
