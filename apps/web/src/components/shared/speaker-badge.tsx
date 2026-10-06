import { Bot, Stethoscope, User, type LucideIcon } from 'lucide-react';

import { cn } from '@/lib/utils';
import type { Speaker } from '@/types/api';

/**
 * Who said a turn.
 *
 * Given its own visual language, distinct from the risk and emotion scales,
 * because it is a different kind of fact and must not be mistaken for a
 * finding — a subject's turn coloured like a risk level would read as a
 * prediction.
 *
 * Lives in `components/shared` because two features draw it: the transcript row
 * and the analysis inspector's header. It was born in `features/messages`, and
 * the alternative to moving it was a second copy (the same move `Field` made in
 * M3b).
 */

export const SPEAKER_LABELS: Record<Speaker, string> = {
  SUBJECT: 'Subject',
  COUNSELOR: 'Counsellor',
  SYSTEM: 'System',
};

const SPEAKER_STYLE: Record<Speaker, { icon: LucideIcon; className: string }> = {
  SUBJECT: { icon: User, className: 'text-primary bg-primary/10 border-primary/20' },
  COUNSELOR: {
    icon: Stethoscope,
    className: 'text-foreground bg-surface-elevated border-border',
  },
  SYSTEM: {
    icon: Bot,
    className: 'text-muted-foreground bg-surface/60 border-border border-dashed',
  },
};

export function SpeakerBadge({ speaker, className }: { speaker: Speaker; className?: string }) {
  const { icon: Icon, className: style } = SPEAKER_STYLE[speaker];

  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-xs font-medium',
        style,
        className,
      )}
    >
      <Icon className="size-3" aria-hidden />
      {SPEAKER_LABELS[speaker]}
    </span>
  );
}

/** The rail down the left of a turn, so speakers are scannable without reading. */
export const SPEAKER_RAIL: Record<Speaker, string> = {
  SUBJECT: 'bg-primary/60',
  COUNSELOR: 'bg-border',
  SYSTEM: 'bg-transparent border-l border-dashed border-border',
};
