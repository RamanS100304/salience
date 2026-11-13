import { CircleHelp, TriangleAlert } from 'lucide-react';

import { EmotionChip } from '@/components/shared/emotion-chip';
import { RiskBadge } from '@/components/shared/risk-badge';
import type { AnalysisResult, Emotion } from '@/types/api';

import type { Certainty } from '../certainty';

/**
 * The finding, as a clinician reads it (M6 review): a risk level and an
 * emotion, as words.
 *
 * No percentages. A finding the model was sure of is shown plainly; one it was
 * not is marked "Uncertain", and an uncertain risk rating adds a note saying to
 * read the message itself (see `certainty.ts` for where the lines are). The
 * confidences are under "Technical details" for the people who run the models.
 *
 * A second emotion, when the model was also confident of one (ADR-079), sits
 * beside the first in a lighter chip: "Sadness" alone hides the despair in
 * "everything is pointless, I feel hopeless".
 */
export function AnalysisSummary({
  result,
  secondaryEmotion = null,
  certainty,
}: {
  result: AnalysisResult;
  secondaryEmotion?: Emotion | null;
  certainty: Certainty;
}) {
  const { riskUncertain, emotionUncertain } = certainty;

  return (
    <div className="space-y-3">
      <div className="grid grid-cols-2 gap-3">
        <section
          aria-label="Risk"
          className="border-border bg-surface/40 space-y-2.5 rounded-lg border p-3"
        >
          <p className="text-muted-foreground text-xs font-medium uppercase tracking-wide">Risk</p>
          <RiskBadge level={result.risk_level} />
          {riskUncertain ? <UncertainMark /> : null}
        </section>

        <section
          aria-label="Emotion"
          className="border-border bg-surface/40 space-y-2.5 rounded-lg border p-3"
        >
          <p className="text-muted-foreground text-xs font-medium uppercase tracking-wide">
            Emotion
          </p>
          <div className="flex flex-wrap items-center gap-1.5">
            <EmotionChip emotion={result.primary_emotion} />
            {secondaryEmotion ? <EmotionChip emotion={secondaryEmotion} secondary /> : null}
          </div>
          {emotionUncertain ? <UncertainMark /> : null}
        </section>
      </div>

      {riskUncertain ? (
        <div
          role="note"
          className="border-risk-medium/30 bg-risk-medium/5 flex gap-3 rounded-lg border px-4 py-3"
        >
          <TriangleAlert className="text-risk-medium mt-0.5 size-4 shrink-0" aria-hidden />
          <div className="space-y-1">
            <p className="text-sm font-medium">Uncertain — read carefully</p>
            <p className="text-muted-foreground text-sm leading-relaxed">
              The model was not sure of this rating. Read the message itself rather than rely on it.
              {result.risk_level === 'High'
                ? ' It is not counted as high risk in the figures.'
                : ''}
            </p>
          </div>
        </div>
      ) : null}
    </div>
  );
}

function UncertainMark() {
  return (
    <p className="text-risk-medium flex items-center gap-1 text-xs font-medium">
      <CircleHelp className="size-3.5" aria-hidden />
      Uncertain
    </p>
  );
}
