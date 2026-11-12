'use client';

import { Loader2, Plus, Tag as TagIcon } from 'lucide-react';
import * as React from 'react';

import { Button } from '@/components/ui/button';
import type { TranscriptMessage } from '@/types/api';

import { useAnalysis } from '../context';
import { ROLE_LABELS } from '../notes';
import { TagChip } from '@/components/shared/tag-chip';
import { TagPicker } from './tag-picker';

/**
 * Everyone's tags on a turn, and the viewer's way to change their own.
 *
 * Tags belong to the person who made them (ADR-045), so the section keeps two
 * things apart that look alike. The viewer's own tags carry a remove control and
 * sit under "Yours". Other people's are shown, with who applied them, and have no
 * control at all — they are not the viewer's to change, so there is nothing to
 * disable and nothing to explain (invariant 10).
 */
export function TagsSection({ message }: { message: TranscriptMessage }) {
  const { viewer, tagging } = useAnalysis();
  const [picking, setPicking] = React.useState(false);
  const headingId = React.useId();

  const canTag = viewer.permissions.includes('tag:write');
  const tags = message.tags ?? [];
  const mine = tags.filter((tag) => tag.tagged_by.id === viewer.id);
  const others = tags.filter((tag) => tag.tagged_by.id !== viewer.id);
  const saving = tagging.saving.has(message.id);

  return (
    <section aria-labelledby={headingId} className="space-y-3">
      <h3 id={headingId} className="flex items-center gap-2 text-sm font-medium">
        <TagIcon className="text-muted-foreground size-4" aria-hidden />
        Tags
        {saving ? (
          <span
            role="status"
            className="text-muted-foreground flex items-center gap-1.5 text-xs font-normal"
          >
            <Loader2 className="size-3 animate-spin" aria-hidden />
            Saving…
          </span>
        ) : null}
      </h3>

      {canTag ? (
        <div className="space-y-2">
          <p className="text-muted-foreground text-xs">Yours</p>
          <div className="flex flex-wrap items-center gap-1.5">
            {mine.map((tag) => (
              <TagChip
                key={tag.id}
                name={tag.name}
                color={tag.color}
                onRemove={() => tagging.toggle(message.id, tag)}
              />
            ))}
            {mine.length === 0 ? (
              <span className="text-muted-foreground text-sm">
                You have not tagged this message.
              </span>
            ) : null}
            {!picking ? (
              <Button
                variant="outline"
                size="sm"
                className="h-7 gap-1 px-2 text-xs"
                onClick={() => setPicking(true)}
              >
                <Plus aria-hidden />
                Add tag
              </Button>
            ) : null}
          </div>

          {picking ? <TagPicker message={message} onClose={() => setPicking(false)} /> : null}
        </div>
      ) : (
        <p className="text-muted-foreground text-sm">Your role can see tags but not apply them.</p>
      )}

      <div className="space-y-2">
        <p className="text-muted-foreground text-xs">Applied by others</p>
        {others.length === 0 ? (
          <p className="text-muted-foreground text-sm">No one else has tagged this message.</p>
        ) : (
          <ul className="space-y-1.5">
            {others.map((tag) => (
              <li
                key={`${tag.id}:${tag.tagged_by.id}`}
                className="flex flex-wrap items-center gap-2"
              >
                <TagChip name={tag.name} color={tag.color} />
                <span className="text-muted-foreground text-xs">
                  {tag.tagged_by.full_name} ({ROLE_LABELS[tag.tagged_by.role]})
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
