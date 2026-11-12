import { X } from 'lucide-react';

import { cn } from '@/lib/utils';
import type { TagColor } from '@/types/api';

/*
 * Moved here from `features/analysis` in M8, unchanged: search results show
 * tags too, and a feature may not import another feature's components
 * (frontend invariant 11). The same move `SpeakerBadge` and `Field` made.
 */

/** Tailwind classes per palette slot. Static strings, so the compiler can see them. */
export const TAG_STYLES: Record<TagColor, { readonly dot: string; readonly chip: string }> = {
  SLATE: { dot: 'bg-tag-slate', chip: 'border-tag-slate/40 bg-tag-slate/15' },
  BLUE: { dot: 'bg-tag-blue', chip: 'border-tag-blue/40 bg-tag-blue/15' },
  TEAL: { dot: 'bg-tag-teal', chip: 'border-tag-teal/40 bg-tag-teal/15' },
  GREEN: { dot: 'bg-tag-green', chip: 'border-tag-green/40 bg-tag-green/15' },
  AMBER: { dot: 'bg-tag-amber', chip: 'border-tag-amber/40 bg-tag-amber/15' },
  ORANGE: { dot: 'bg-tag-orange', chip: 'border-tag-orange/40 bg-tag-orange/15' },
  PINK: { dot: 'bg-tag-pink', chip: 'border-tag-pink/40 bg-tag-pink/15' },
  PURPLE: { dot: 'bg-tag-purple', chip: 'border-tag-purple/40 bg-tag-purple/15' },
};

/**
 * A tag as a chip: a coloured dot, its name, and who applied it.
 *
 * The hue helps someone find a tag again; the name is its meaning (ADR-045), so
 * the name is always printed and the dot is `aria-hidden`. Who applied it is in
 * the title and read aloud, because on a turn several people may have used the
 * same word and "urgent" from a Reviewer is not "urgent" from an Admin.
 */

interface TagChipProps {
  name: string;
  color: TagColor;
  /** Who applied it, shown on hover and read aloud. */
  appliedBy?: readonly string[];
  size?: 'sm' | 'md';
  /** Present only on the caller's own tags: removes the tag from this turn. */
  onRemove?: () => void;
  className?: string;
}

export function TagChip({
  name,
  color,
  appliedBy,
  size = 'md',
  onRemove,
  className,
}: TagChipProps) {
  const style = TAG_STYLES[color];
  const who = appliedBy && appliedBy.length > 0 ? `Applied by ${appliedBy.join(', ')}` : undefined;

  return (
    <span
      title={who}
      className={cn(
        'text-foreground inline-flex max-w-full items-center gap-1.5 rounded-md border font-medium',
        size === 'sm' ? 'px-1.5 py-0.5 text-[11px]' : 'px-2 py-0.5 text-xs',
        style.chip,
        className,
      )}
    >
      <span className={cn('size-1.5 shrink-0 rounded-full', style.dot)} aria-hidden />
      <span className="truncate">{name}</span>
      {who ? <span className="sr-only">. {who}</span> : null}
      {onRemove ? (
        <button
          type="button"
          onClick={onRemove}
          className="text-muted-foreground hover:text-foreground focus-visible:ring-ring/50 -mr-0.5 rounded-sm focus-visible:outline-none focus-visible:ring-2"
        >
          <X className="size-3" aria-hidden />
          <span className="sr-only">Remove tag {name}</span>
        </button>
      ) : null}
    </span>
  );
}
