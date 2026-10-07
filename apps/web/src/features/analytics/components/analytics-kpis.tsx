import { BrainCircuit, Gauge, TriangleAlert, UsersRound } from 'lucide-react';

import { KpiCard } from '@/components/shared/kpi-card';
import { formatConfidence, formatNumber } from '@/lib/format';
import type { AnalyticsKpis } from '@/types/api';

import { formatConfidenceSpread, formatScore, plural, scoreWords } from '../describe';

/**
 * The four headline figures M2 laid out on the dashboard, now filled in.
 *
 * Each card says what its number counts — over which turns, against which
 * threshold — because a figure on a decision-support dashboard that has to be
 * guessed at is worse than none. A figure that cannot be computed shows an em
 * dash, never a zero (ADR-056): a mean of no values is unknown, not nothing.
 */
export function AnalyticsKpiGrid({
  kpis,
  firstCard = 'people',
}: {
  kpis: AnalyticsKpis;
  /** The subject and conversation pages replace "People" with mean risk. */
  firstCard?: 'people' | 'risk';
}) {
  const unknown = (
    <span className="text-muted-foreground" title="Nothing to measure in this range">
      —
    </span>
  );
  const confidenceSpread = formatConfidenceSpread(kpis.confidence);

  return (
    <section aria-label="Key figures" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      {firstCard === 'people' ? (
        <KpiCard
          label="People"
          icon={UsersRound}
          value={kpis.people}
          description={`${plural(kpis.people_active, 'subject')} with turns in this range, in ${plural(kpis.sessions_active, 'conversation')}`}
        />
      ) : (
        <KpiCard
          label="Mean risk"
          icon={Gauge}
          value={kpis.risk.mean === null ? unknown : formatScore(kpis.risk.mean)}
          description={
            kpis.risk.mean === null
              ? 'No analysed turns yet'
              : `${scoreWords(kpis.risk.mean)} · Low 1, Medium 2, High 3${
                  kpis.risk.sd === null ? '' : ` · SD ${formatScore(kpis.risk.sd)}`
                }`
          }
        />
      )}
      <KpiCard
        label="Messages analysed"
        icon={BrainCircuit}
        value={kpis.analysed}
        description={
          kpis.subject_turns === 0
            ? 'No subject turns in this range'
            : `of ${plural(kpis.subject_turns, 'subject turn')}${
                kpis.awaiting ? ` · ${formatNumber(kpis.awaiting)} awaiting analysis` : ''
              }`
        }
      />
      <KpiCard
        label="High-risk messages"
        icon={TriangleAlert}
        accentClassName="text-risk-high"
        value={kpis.high_risk}
        description={`Rated High with at least ${formatConfidence(kpis.high_risk_threshold)} confidence, your threshold`}
      />
      <KpiCard
        label="Average confidence"
        icon={Gauge}
        value={kpis.confidence.mean === null ? unknown : kpis.confidence.mean}
        format="percent"
        description={
          kpis.confidence.mean === null
            ? 'No analysed turns yet'
            : `The risk model's mean${confidenceSpread ? `, ${confidenceSpread} (one SD)` : ', one value so no spread'}`
        }
      />
    </section>
  );
}
