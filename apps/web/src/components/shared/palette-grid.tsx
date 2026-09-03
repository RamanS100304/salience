import type { Emotion, RiskLevel } from '@salience/contracts';

import { EMOTION_ORDER, EMOTION_TOKENS, RISK_ORDER, RISK_TOKENS } from '@/lib/design/tokens';

/**
 * The semantic palette, rendered from the token records.
 *
 * Driven by the same objects the charts and badges consume, so this is a live
 * view of the design system rather than a picture of it. If a hue changes in
 * `lib/design/tokens.ts`, this changes with it.
 */

function Swatch({ color, label, caption }: { color: string; label: string; caption: string }) {
  return (
    <div className="border-border bg-surface/40 flex items-center gap-3 rounded-lg border p-3">
      <span
        className="size-8 shrink-0 rounded-md ring-1 ring-inset ring-white/10"
        style={{ backgroundColor: color }}
        aria-hidden
      />
      <div className="min-w-0">
        <p className="truncate text-sm font-medium">{label}</p>
        <p className="text-muted-foreground truncate text-xs">{caption}</p>
      </div>
    </div>
  );
}

export function EmotionPalette({ emotions }: { emotions?: readonly Emotion[] }) {
  const order = emotions ?? EMOTION_ORDER;
  return (
    <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
      {order.map((emotion) => {
        const token = EMOTION_TOKENS[emotion];
        return (
          <Swatch
            key={emotion}
            color={token.hex}
            label={token.label}
            caption={`${token.valence} valence`}
          />
        );
      })}
    </div>
  );
}

export function RiskPalette({ levels }: { levels?: readonly RiskLevel[] }) {
  const order = levels ?? RISK_ORDER;
  return (
    <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
      {order.map((level) => {
        const token = RISK_TOKENS[level];
        return (
          <Swatch
            key={level}
            color={token.hex}
            label={token.label}
            caption={`ordinal score ${token.score}`}
          />
        );
      })}
    </div>
  );
}
