import { ArrowLeft } from 'lucide-react';
import type { Metadata } from 'next';
import Link from 'next/link';
import { notFound } from 'next/navigation';

import { DisclaimerBanner } from '@/components/shared/disclaimer-banner';
import { PageHeader } from '@/components/shared/page-header';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { getDisclaimerText } from '@/features/analysis/queries';
import { AnalyticsKpiGrid } from '@/features/analytics/components/analytics-kpis';
import { SessionFigures } from '@/features/analytics/components/analytics-notices';
import {
  EmotionPanel,
  RiskByTurnPanel,
  RiskDistributionPanel,
  TransitionsPanel,
} from '@/features/analytics/components/analytics-panels';
import { getSessionAnalytics, readTimeZone } from '@/features/analytics/queries';
import { eager } from '@/lib/api/eager';
import { ApiError } from '@/lib/api/problem';

interface SessionAnalyticsPageProps {
  params: Promise<{ personId: string; sessionId: string }>;
}

export const metadata: Metadata = { title: 'Conversation analytics' };

/**
 * One conversation, whole: its figures, its risk turn by turn, and a summary
 * composed from them.
 *
 * A separate route from the workspace on purpose. The workspace is the page
 * people spend their time on and is already 249 kB (START-HERE §0); its charts
 * would add Recharts to it for a view most visits never open. Here they cost
 * nothing until asked for, and the workspace carries only a link.
 *
 * As on the workspace, the subject in the address is checked against the
 * conversation rather than trusted (M5b): a conversation reachable under
 * another subject's path would make every link on this page point at the wrong
 * subject.
 */
export default async function SessionAnalyticsPage({ params }: SessionAnalyticsPageProps) {
  const { personId, sessionId } = await params;
  const pendingAnalytics = eager(getSessionAnalytics(sessionId));
  const pendingDisclaimer = getDisclaimerText();
  const timeZone = await readTimeZone();

  let analytics;
  try {
    analytics = await pendingAnalytics();
  } catch (error) {
    if (error instanceof ApiError && (error.isNotFound || error.isForbidden)) notFound();
    throw error;
  }

  const { session, kpis } = analytics;
  if (session.person_id !== personId) notFound();
  const workspaceHref = `/persons/${session.person_id}/sessions/${session.id}`;

  return (
    <div className="space-y-8">
      <PageHeader
        title={session.title}
        eyebrow={
          <>
            <Link
              href={`/persons/${session.person_id}`}
              className="text-muted-foreground hover:text-foreground focus-visible:ring-ring/40 rounded text-sm transition-colors focus-visible:outline-none focus-visible:ring-2"
            >
              {session.person_code}
            </Link>
            <Badge variant="outline">Conversation analytics</Badge>
          </>
        }
        actions={
          <Button asChild variant="outline">
            <Link href={workspaceHref}>
              <ArrowLeft aria-hidden />
              Open the conversation
            </Link>
          </Button>
        }
      />

      <Card className="bg-surface/60 space-y-3 p-5">
        <h2 className="text-sm font-medium">Summary</h2>
        <p className="text-sm leading-relaxed">{analytics.summary}</p>
        <p className="text-muted-foreground text-xs">
          Composed from the figures on this page by a fixed template. It describes what the models
          output, not the person.
        </p>
      </Card>

      <SessionFigures
        session={session}
        wordsPerTurn={analytics.words_per_turn}
        timeZone={timeZone}
      />

      <AnalyticsKpiGrid kpis={kpis} firstCard="risk" />

      <div className="grid gap-6 lg:grid-cols-3">
        <RiskByTurnPanel
          className="lg:col-span-2"
          turns={analytics.turns}
          workspaceHref={workspaceHref}
        />
        <RiskDistributionPanel
          distribution={analytics.risk_distribution}
          analysed={kpis.analysed}
        />
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <EmotionPanel distribution={analytics.emotion_distribution} />
        <TransitionsPanel transitions={analytics.transitions} />
      </div>

      <DisclaimerBanner text={await pendingDisclaimer} />
    </div>
  );
}
