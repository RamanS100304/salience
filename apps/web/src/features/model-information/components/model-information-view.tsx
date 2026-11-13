import { Activity, AlertTriangle, ChevronDown, Info, Smile, Wrench } from 'lucide-react';

import { EmotionChip } from '@/components/shared/emotion-chip';
import { RiskBadge } from '@/components/shared/risk-badge';
import { Card, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import type {
  ActiveModels,
  ModelComponent,
  ModelDescription,
  ModelInformation,
  ModelSummary,
} from '@/types/api';

import { formatScore, formatShare, riskRanges } from '../format';

import { RiskScale } from './risk-scale';

/**
 * The Model information page's body (M9).
 *
 * Written for a clinician: what each model does, how a score becomes a rating,
 * what each emotion means, and what the models are known to get wrong. **Every
 * number and every sentence about the models comes from the API** — the model
 * card and the notes beside it, through `/models/information` — so the page
 * stays true when the models are retrained (ADR-080). What is written here is
 * only how the app uses those lines, which ADR-078 and ADR-079 fix.
 *
 * Short names ("Risk model v3") are in the body for every role; the full names
 * and versions from `GET /models` are folded under Technical details, open to
 * every role on this page (ADR-081).
 */
export function ModelInformationView({
  active,
  information,
}: {
  active: ActiveModels;
  information: ModelInformation;
}) {
  const { description } = information;

  return (
    <div className="space-y-10">
      {description ? (
        <>
          <RunningModels description={description} />
          {description.notes === 'current' ? null : <NotesNotice notes={description.notes} />}
          <RiskSection description={description} />
          <EmotionSection description={description} />
          <LimitationsSection limitations={description.limitations} />
        </>
      ) : (
        <Section title="About these models">
          <p className="text-muted-foreground max-w-prose text-sm leading-relaxed">
            The models running now came without a model card, so there are no cut-offs, emotion
            meanings or known limitations to show here.
          </p>
        </Section>
      )}

      <TechnicalDetails active={active} notes={description?.notes ?? null} />
    </div>
  );
}

// --------------------------------------------------------------- sections --

function Section({
  title,
  lead,
  children,
}: {
  title: string;
  lead?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <section aria-label={title} className="space-y-4">
      <div className="space-y-1.5">
        <h2 className="text-base font-semibold tracking-tight">{title}</h2>
        {lead ? (
          <p className="text-muted-foreground max-w-prose text-sm leading-relaxed">{lead}</p>
        ) : null}
      </div>
      {children}
    </section>
  );
}

function RunningModels({ description }: { description: ModelDescription }) {
  return (
    <Section title="The models running now">
      <div className="grid gap-4 sm:grid-cols-2">
        <ModelCard
          icon={<Activity className="text-risk-high size-5" aria-hidden />}
          fallback="Risk model"
          summary={description.risk_model}
        />
        <ModelCard
          icon={<Smile className="text-emotion-hope size-5" aria-hidden />}
          fallback="Emotion model"
          summary={description.emotion_model}
        />
      </div>
    </Section>
  );
}

function ModelCard({
  icon,
  fallback,
  summary,
}: {
  icon: React.ReactNode;
  fallback: string;
  summary: ModelSummary;
}) {
  return (
    <Card>
      <CardHeader className="space-y-3">
        {icon}
        <CardTitle className="text-base">{summary.name ?? fallback}</CardTitle>
        {summary.does ? (
          <CardDescription className="leading-relaxed">{summary.does}</CardDescription>
        ) : null}
      </CardHeader>
    </Card>
  );
}

function NotesNotice({ notes }: { notes: 'stale' | 'absent' }) {
  return (
    <div
      role="note"
      className="border-border bg-surface/60 flex items-start gap-3 rounded-lg border px-4 py-3"
    >
      <Info className="text-muted-foreground mt-0.5 size-4 shrink-0" aria-hidden />
      <p className="text-muted-foreground text-sm leading-relaxed">
        {notes === 'stale'
          ? 'The plain-language notes beside the model card were written for different model files, so they are not shown. Everything below comes from the model card the running models use.'
          : 'No plain-language notes came with these models. Everything below comes from the model card the running models use.'}
      </p>
    </div>
  );
}

function RiskSection({ description }: { description: ModelDescription }) {
  const ranges = riskRanges(description.risk_bands);
  const measuredOn = description.catches_measured_on;

  return (
    <Section
      title="How a risk rating is decided"
      lead="The risk model gives each message a score between 0 and 1. The higher the score, the more the message reads like the messages of people at risk of suicide that the model learned from. Two lines on that score decide the rating."
    >
      <Card className="space-y-5 p-6">
        <RiskScale ranges={ranges} />

        <dl className="divide-border divide-y">
          {ranges.map((range, index) => (
            <div
              key={range.level}
              className="grid gap-x-6 gap-y-1.5 py-3 first:pt-0 last:pb-0 sm:grid-cols-[8rem_12.5rem_1fr]"
            >
              <dt>
                <RiskBadge level={range.level} />
              </dt>
              <dd className="font-mono text-sm tabular-nums">Score {range.words}</dd>
              <dd className="text-muted-foreground text-sm leading-relaxed">
                {range.catches === null
                  ? range.level === 'Low'
                    ? 'Below both lines.'
                    : null
                  : index === 0
                    ? `When this line was set, it caught ${formatShare(range.catches)} at-risk messages${measuredOn ? ` (${measuredOn})` : ''}.`
                    : `Together with High, this line caught ${formatShare(range.catches)} of them.`}
              </dd>
            </div>
          ))}
        </dl>

        {description.cutoffs_reason ? (
          <p className="border-risk-medium/40 text-foreground/90 border-l-2 pl-3 text-sm leading-relaxed">
            {description.cutoffs_reason}
          </p>
        ) : null}
      </Card>
    </Section>
  );
}

function EmotionSection({ description }: { description: ModelDescription }) {
  return (
    <Section
      title="How an emotion is chosen"
      lead={`The emotion model scores each of eight emotions separately. An emotion is shown when its score reaches its own line. If more than one does, the strongest is shown${
        description.second_emotion
          ? ', and the next strongest beside it, marked “Also present”'
          : ''
      }. If none does, the message is shown as Neutral.`}
    >
      <Card className="p-2 sm:p-3">
        <div
          role="table"
          aria-label="The eight emotions"
          className="divide-border divide-y text-sm"
        >
          <div
            role="row"
            className="text-muted-foreground hidden gap-x-4 px-3 py-2 text-xs font-medium uppercase tracking-wide sm:grid sm:grid-cols-[8rem_1fr_7rem]"
          >
            <span role="columnheader">Emotion</span>
            <span role="columnheader">What it means</span>
            <span role="columnheader" className="sm:text-right">
              Shown from
            </span>
          </div>
          {description.emotions.map((item) => (
            <div
              key={item.emotion}
              role="row"
              className="grid grid-cols-[1fr_auto] items-start gap-x-4 gap-y-1 px-3 py-2.5 sm:grid-cols-[8rem_1fr_7rem]"
            >
              <span role="cell">
                <EmotionChip emotion={item.emotion} />
              </span>
              <span
                role="cell"
                className="text-muted-foreground col-span-2 row-start-2 leading-relaxed sm:col-span-1 sm:row-start-auto"
              >
                {item.meaning ?? (
                  <span className="italic">No description came with the model.</span>
                )}
              </span>
              <span
                role="cell"
                className="col-start-2 row-start-1 font-mono tabular-nums sm:col-start-auto sm:row-start-auto sm:text-right"
              >
                <span className="sr-only">Shown from a score of </span>
                {formatScore(item.cutoff)}
              </span>
            </div>
          ))}
        </div>
      </Card>
    </Section>
  );
}

function LimitationsSection({ limitations }: { limitations: readonly string[] }) {
  return (
    <Section title="What the models are known to get wrong">
      {limitations.length > 0 ? (
        <Card className="px-2 sm:px-3">
          <ul className="divide-border divide-y">
            {limitations.map((limitation) => (
              <li
                key={limitation}
                className="flex items-start gap-3 px-3 py-3 text-sm leading-relaxed"
              >
                <AlertTriangle className="text-risk-medium mt-0.5 size-4 shrink-0" aria-hidden />
                {limitation}
              </li>
            ))}
          </ul>
        </Card>
      ) : (
        <p className="text-muted-foreground max-w-prose text-sm leading-relaxed">
          No limitations came with these models. That does not mean they have none.
        </p>
      )}
    </Section>
  );
}

// ------------------------------------------------------ technical details --

const PART_LABEL: Record<'distress' | 'emotion' | 'explainability', string> = {
  distress: 'Risk',
  emotion: 'Emotion',
  explainability: 'Highlighted words',
};

const NOTES_LABEL: Record<ModelDescription['notes'], string> = {
  current: 'Written for these model files',
  stale: 'Written for other model files, so not shown',
  absent: 'None',
};

/**
 * Names and versions, folded (ADR-081). A native `<details>`, so it opens
 * without JavaScript and is a keyboard control as it stands.
 */
function TechnicalDetails({
  active,
  notes,
}: {
  active: ActiveModels;
  notes: ModelDescription['notes'] | null;
}) {
  const parts = (['distress', 'emotion', 'explainability'] as const).map((part) => ({
    part,
    component: active[part],
  }));

  return (
    <details className="border-border group rounded-lg border">
      <summary className="hover:bg-accent/30 focus-visible:ring-ring/50 flex cursor-pointer list-none items-center gap-2 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 [&::-webkit-details-marker]:hidden">
        <Wrench className="text-muted-foreground size-4" aria-hidden />
        Technical details
        <span className="text-muted-foreground text-xs font-normal">Model names and versions</span>
        <ChevronDown
          className="text-muted-foreground ml-auto size-4 shrink-0 transition-transform group-open:rotate-180"
          aria-hidden
        />
      </summary>

      <div className="border-border space-y-4 border-t px-3 py-3 text-sm">
        <dl className="grid gap-x-6 gap-y-2 sm:grid-cols-[10rem_1fr]">
          <dt className="text-muted-foreground">Provider</dt>
          <dd className="font-mono">{active.provider}</dd>
          {notes ? (
            <>
              <dt className="text-muted-foreground">Notes beside the card</dt>
              <dd>{NOTES_LABEL[notes]}</dd>
            </>
          ) : null}
        </dl>

        <ul className="divide-border divide-y">
          {parts.map(({ part, component }) => (
            <ComponentRow key={part} label={PART_LABEL[part]} component={component} />
          ))}
        </ul>
      </div>
    </details>
  );
}

function ComponentRow({ label, component }: { label: string; component: ModelComponent }) {
  return (
    <li className="grid gap-x-6 gap-y-1 py-2.5 first:pt-0 last:pb-0 sm:grid-cols-[10rem_1fr]">
      <span className="text-muted-foreground">{label}</span>
      <div className="min-w-0 space-y-0.5">
        <p className="font-medium">{component.name}</p>
        <p className="text-muted-foreground break-all font-mono text-xs">{component.version}</p>
        <p className="text-muted-foreground text-xs">
          {component.model_version_id
            ? 'Has analysed messages on this database.'
            : 'Has not analysed any message on this database yet.'}
        </p>
      </div>
    </li>
  );
}
