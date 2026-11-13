import { EMOTION_TOKENS } from '@/lib/design/tokens';
import { cn } from '@/lib/utils';
import type { Emotion } from '@/types/api';

/**
 * The predicted emotion, keyed exhaustively to the eight ADR-015 labels.
 *
 * Each label has its own pair of classes, written out in full because Tailwind
 * only generates a class it can read as a literal. The record is typed by the
 * generated `Emotion` union: an emotion the API adds fails to compile here
 * until it has a hue, instead of arriving as a chip with no dot.
 *
 * The label stays in the foreground colour and only the dot, border and wash
 * take the hue. Several of the eight (violet, zinc) are too dark on the dark
 * surface to carry 12px text, and a chip whose name cannot be read has lost the
 * one thing that was not decoration.
 *
 * `secondary` is the second emotion the model was also confident of (ADR-079):
 * the same hue on its dot and a dashed border, no wash and quieter text, so the
 * first emotion still reads first, and its own screen-reader label.
 */
const EMOTION_STYLE: Record<Emotion, { dot: string; chip: string }> = {
  Despair: { dot: 'bg-emotion-despair', chip: 'bg-emotion-despair/10 border-emotion-despair/30' },
  Anxiety: { dot: 'bg-emotion-anxiety', chip: 'bg-emotion-anxiety/10 border-emotion-anxiety/30' },
  Anger: { dot: 'bg-emotion-anger', chip: 'bg-emotion-anger/10 border-emotion-anger/30' },
  Sadness: { dot: 'bg-emotion-sadness', chip: 'bg-emotion-sadness/10 border-emotion-sadness/30' },
  Fear: { dot: 'bg-emotion-fear', chip: 'bg-emotion-fear/10 border-emotion-fear/30' },
  Hope: { dot: 'bg-emotion-hope', chip: 'bg-emotion-hope/10 border-emotion-hope/30' },
  Neutral: { dot: 'bg-emotion-neutral', chip: 'bg-emotion-neutral/10 border-emotion-neutral/30' },
  Joy: { dot: 'bg-emotion-joy', chip: 'bg-emotion-joy/10 border-emotion-joy/30' },
};

interface EmotionChipProps {
  emotion: Emotion;
  size?: 'sm' | 'md';
  secondary?: boolean;
  className?: string;
}

export function EmotionChip({
  emotion,
  size = 'md',
  secondary = false,
  className,
}: EmotionChipProps) {
  const style = EMOTION_STYLE[emotion];

  return (
    <span
      className={cn(
        'text-foreground inline-flex items-center gap-1.5 rounded-md border font-medium',
        size === 'sm' ? 'px-1.5 py-0.5 text-[11px]' : 'px-2 py-0.5 text-xs',
        style.chip,
        secondary && 'text-muted-foreground border-dashed bg-transparent',
        className,
      )}
      title={secondary ? 'Also present' : undefined}
    >
      <span className={cn('size-1.5 rounded-full', style.dot)} aria-hidden />
      <span className="sr-only">{secondary ? 'Also present: ' : 'Emotion: '}</span>
      {EMOTION_TOKENS[emotion].label}
    </span>
  );
}
