import { Cpu } from 'lucide-react';
import type { Metadata } from 'next';

import { ModulePlaceholder } from '@/components/shared/module-placeholder';
import { requirePermission } from '@/features/auth/queries';

export const metadata: Metadata = { title: 'Model information' };

export default async function ModelInformationPage() {
  // Hiding the navigation entry is not protection; the route asserts
  // the same capability the sidebar filters on.
  await requirePermission('model:read');

  return (
    <ModulePlaceholder
      title="Model information"
      module="Module 9"
      icon={Cpu}
      description="Which model produced a prediction, which version it was, and how it performs."
      delivers={[
        'The active distress, emotion and explainability models, with their provider, name and version.',
        'Reported metrics per model version — F1, accuracy, and the dataset it was evaluated on.',
        'Measured inference latency, collected on every prediction since Module 4.',
        'A permanent record of superseded versions, so a historical prediction stays attributable.',
      ]}
    />
  );
}
