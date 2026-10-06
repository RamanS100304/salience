import { ConfidenceMeter } from '@/components/shared/confidence-meter';
import { EmotionChip } from '@/components/shared/emotion-chip';
import { RiskBadge } from '@/components/shared/risk-badge';
import type { AnalysisResult } from '@/types/api';

/**
 * The finding: a risk level and an emotion, each with how sure the model was.
 *
 * Two cards side by side. The confidence is printed as a number and drawn as a
 * bar, in the brand colour rather than a risk hue — a long red bar under a "Low"
 * badge would say the opposite of what the number means.
 */
export function AnalysisSummary({ result }: { result: AnalysisResult }) {
  return (
    <div className="grid grid-cols-2 gap-3">
      <section
        aria-label="Risk"
        className="border-border bg-surface/40 space-y-3 rounded-lg border p-3"
      >
        <p className="text-muted-foreground text-xs font-medium uppercase tracking-wide">Risk</p>
        <RiskBadge level={result.risk_level} />
        <ConfidenceMeter value={result.risk_confidence} label="Risk confidence" />
      </section>

      <section
        aria-label="Emotion"
        className="border-border bg-surface/40 space-y-3 rounded-lg border p-3"
      >
        <p className="text-muted-foreground text-xs font-medium uppercase tracking-wide">Emotion</p>
        <EmotionChip emotion={result.primary_emotion} />
        <ConfidenceMeter value={result.emotion_confidence} label="Emotion confidence" />
      </section>
    </div>
  );
}
