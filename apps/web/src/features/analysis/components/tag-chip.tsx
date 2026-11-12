import { cn } from '@/lib/utils';
import { TagChip } from '@/components/shared/tag-chip';
import type { AppliedTag } from '@/types/api';

import { type TagGroup, groupTags } from '../tags';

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
