import { Activity, ArrowRight, BrainCircuit, Gauge, TriangleAlert, UsersRound } from 'lucide-react';
import type { Metadata } from 'next';
import Link from 'next/link';

import { DisclaimerBanner } from '@/components/shared/disclaimer-banner';
import { KpiCard } from '@/components/shared/kpi-card';
import { PageHeader } from '@/components/shared/page-header';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { getCurrentUser } from '@/features/auth/queries';

export const metadata: Metadata = { title: 'Dashboard' };

/**
 * Conversation Intelligence.
 *
 * The signed-in landing page. Its KPI row is the layout M6 populates — the
 * cards are real components in their real positions, showing an em dash rather
 * than a fabricated zero, because a dashboard that invents numbers is worse
 * than one that admits it has none. The moment the analytics endpoints exist,
 * the values arrive and nothing here moves.
 */

const KPIS = [
  {
    label: 'People',
    icon: UsersRound,
    description: 'Pseudonymous subjects under analysis',
  },
  {
    label: 'Messages analysed',
    icon: BrainCircuit,
    description: 'Across every conversation session',
  },
  {
    label: 'High-risk messages',
    icon: TriangleAlert,
    description: 'Above your configured threshold',
    accentClassName: 'text-risk-high',
  },
  {
    label: 'Average confidence',
    icon: Gauge,
    description: 'Mean model confidence, with its spread',
  },
] as const;

const GETTING_STARTED = [
  {
    step: '01',
    title: 'Add a person',
    body: 'Create a pseudonymous subject. No name, email, or contact field exists anywhere in the schema — that is enforced by the database, not by policy.',
  },
  {
    step: '02',
    title: 'Import a conversation',
    body: 'Paste a transcript or import CSV and JSON. Each message is stored in sequence with its timestamp and speaker.',
  },
  {
    step: '03',
    title: 'Read the explanation',
    body: 'Every message gets a risk level, an emotion, a confidence score, and the per-word weights that drove them.',
  },
] as const;

export default async function DashboardPage() {
  const user = await getCurrentUser();
  const firstName = user.full_name.trim().split(/\s+/)[0] ?? user.full_name;

  return (
    <div className="space-y-8">
      <PageHeader
        title={`Welcome back, ${firstName}`}
        description="Conversation intelligence across every subject and session you have access to."
        actions={
          <Button asChild>
            <Link href="/persons">
              Add a person
              <ArrowRight aria-hidden />
            </Link>
          </Button>
        }
      />

      <section aria-label="Key metrics" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {KPIS.map((kpi) => (
          <KpiCard
            key={kpi.label}
            label={kpi.label}
            icon={kpi.icon}
            accentClassName={'accentClassName' in kpi ? kpi.accentClassName : undefined}
            value={
              <span className="text-muted-foreground" title="No analysed conversations yet">
                —
              </span>
            }
            description={kpi.description}
          />
        ))}
      </section>

      <section className="space-y-4">
        <div className="space-y-1">
          <h2 className="text-lg font-semibold tracking-tight">Getting started</h2>
          <p className="text-muted-foreground text-sm">
            Three steps from an empty workspace to an explained conversation.
          </p>
        </div>

        <div className="grid gap-4 sm:grid-cols-3">
          {GETTING_STARTED.map((item) => (
            <Card key={item.step} className="bg-surface/60">
              <CardContent className="space-y-3 p-5">
                <span className="text-primary font-mono text-xs font-medium">{item.step}</span>
                <p className="text-sm font-medium">{item.title}</p>
                <p className="text-muted-foreground text-sm leading-relaxed">{item.body}</p>
              </CardContent>
            </Card>
          ))}
        </div>
      </section>

      <section className="space-y-4">
        <div className="border-border bg-surface/40 flex flex-wrap items-center justify-between gap-4 rounded-xl border px-5 py-4">
          <div className="flex items-start gap-3">
            <Activity className="text-primary mt-0.5 size-4 shrink-0" aria-hidden />
            <div className="space-y-1">
              <p className="text-sm font-medium">Analytics arrive in Module 6</p>
              <p className="text-muted-foreground text-sm leading-relaxed">
                Risk and emotion trends, the confidence distribution, the activity heatmap, and the
                risk transition matrix all render into the grid above.
              </p>
            </div>
          </div>
          <Button asChild variant="outline" size="sm">
            <Link href="/analytics">See what is planned</Link>
          </Button>
        </div>

        <DisclaimerBanner />
      </section>
    </div>
  );
}
