import { BarChart3 } from 'lucide-react';
import type { Metadata } from 'next';

import { ModulePlaceholder } from '@/components/shared/module-placeholder';

export const metadata: Metadata = { title: 'Analytics' };

export default function AnalyticsPage() {
  return (
    <ModulePlaceholder
      title="Analytics"
      module="Module 6"
      icon={BarChart3}
      description="Risk, emotion and confidence measured across sessions, people and time."
      delivers={[
        'Risk, emotion and confidence trends bucketed by day, week or month, with a moving average.',
        'Emotion distribution across the eight frozen labels, and the dominant emotion per session.',
        'Average confidence reported with its standard deviation — a mean without spread is misleading.',
        'An activity heatmap of messages per day, and the risk transition matrix that shows Low → High movement between consecutive messages.',
      ]}
    />
  );
}
