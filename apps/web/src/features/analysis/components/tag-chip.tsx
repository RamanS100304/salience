import { X } from 'lucide-react';

import { cn } from '@/lib/utils';
import type { AppliedTag, TagColor } from '@/types/api';

import { type TagGroup, TAG_STYLES, groupTags } from '../tags';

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

/** Everyone's tags on a turn, one chip per name, capped with a "+n". */
export function TagChips({
  tags,
  viewerId = '',
  limit,
  size = 'md',
  className,
}: {
  tags: readonly AppliedTag[];
  viewerId?: string;
  limit?: number;
  size?: 'sm' | 'md';
  className?: string;
}) {
  const groups: TagGroup[] = groupTags(tags, viewerId);
  const shown = limit === undefined ? groups : groups.slice(0, limit);
  const hidden = groups.length - shown.length;

  return (
    <ul aria-label="Tags" className={cn('flex min-w-0 flex-wrap items-center gap-1.5', className)}>
      {shown.map((group) => (
        <li key={group.key} className="min-w-0">
          <TagChip
            name={group.name}
            color={group.color}
            size={size}
            appliedBy={group.appliedBy.map((person) => person.full_name)}
          />
        </li>
      ))}
      {hidden > 0 ? (
        <li className="text-muted-foreground text-[11px]">
          +{hidden}
          <span className="sr-only"> more tags</span>
        </li>
      ) : null}
    </ul>
  );
}
