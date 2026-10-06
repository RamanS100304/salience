'use client';

import { ArrowLeft, Check, Loader2, Plus } from 'lucide-react';
import * as React from 'react';

import { Alert, AlertDescription } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import {
  Command,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
} from '@/components/ui/command';
import { ApiError } from '@/lib/api/problem';
import { TAG_COLOR_ORDER, TAG_TOKENS } from '@/lib/design/tokens';
import { cn } from '@/lib/utils';
import type { Tag, TagColor, TranscriptMessage } from '@/types/api';

import { fetchTags } from '../api';
import { useAnalysis } from '../context';
import { isTagNameTaken, useCreateTag, useTagVocabulary } from '../hooks/use-tags';
import { MAX_TAG_NAME_LENGTH, tagNameProblem } from '../schemas';
import { TAG_STYLES, ownTagIds } from '../tags';

/**
 * Choose among the viewer's own tags, or make a new one.
 *
 * Inline rather than a popover: the inspector is already a scrolling column, and
 * a floating layer inside it fights the scroll and the mobile sheet. It is a
 * `cmdk` list with filtering turned off — the *server* narrows the list by what
 * is typed (`GET /tags?q=`), so a large vocabulary is never shipped to the
 * browser to filter there.
 *
 * Every tag here is the viewer's own (ADR-045); nobody else's vocabulary is
 * reachable. Choosing a tag toggles it on this turn at once and the picker stays
 * open, so several can be applied in a row.
 */
export function TagPicker({
  message,
  onClose,
}: {
  message: TranscriptMessage;
  onClose: () => void;
}) {
  const { viewer, tagging } = useAnalysis();
  const [search, setSearch] = React.useState('');
  const [creating, setCreating] = React.useState<string | null>(null);

  const vocabulary = useTagVocabulary(search);
  const own = new Set(ownTagIds(message.tags ?? [], viewer.id));

  const typed = search.trim();
  const exact = vocabulary.tags.some((tag) => tag.name.toLowerCase() === typed.toLowerCase());
  const problem = typed ? tagNameProblem(typed) : null;
  const canCreate = typed !== '' && !exact && problem === null && !vocabulary.settling;

  if (creating !== null) {
    return (
      <NewTagForm
        initialName={creating}
        messageId={message.id}
        onBack={() => setCreating(null)}
        onDone={onClose}
      />
    );
  }

  return (
    <div className="border-border bg-surface/60 overflow-hidden rounded-lg border">
      <Command shouldFilter={false} label="Your tags" className="rounded-none">
        <CommandInput
          value={search}
          onValueChange={setSearch}
          placeholder="Search your tags, or type a new one"
          maxLength={MAX_TAG_NAME_LENGTH + 10}
          className="h-10"
        />
        <CommandList className="max-h-56">
          {vocabulary.isPending ? (
            <div
              role="status"
              className="text-muted-foreground flex items-center gap-2 px-3 py-6 text-sm"
            >
              <Loader2 className="size-4 animate-spin" aria-hidden />
              Loading your tags…
            </div>
          ) : vocabulary.isError ? (
            <div className="space-y-2 px-3 py-4 text-sm">
              <p className="text-destructive">Your tags could not be loaded.</p>
              <Button variant="outline" size="sm" onClick={() => void vocabulary.refetch()}>
                Try again
              </Button>
            </div>
          ) : (
            <>
              {vocabulary.tags.length === 0 && !canCreate ? (
                <CommandEmpty>
                  {typed
                    ? (problem ?? 'No tag with that name.')
                    : 'You have no tags yet. Type a name to make your first.'}
                </CommandEmpty>
              ) : null}

              {vocabulary.tags.length > 0 ? (
                <CommandGroup heading="Your tags">
                  {vocabulary.tags.map((tag) => (
                    <TagOption
                      key={tag.id}
                      tag={tag}
                      applied={own.has(tag.id)}
                      onSelect={() => tagging.toggle(message.id, tag)}
                    />
                  ))}
                </CommandGroup>
              ) : null}

              {canCreate ? (
                <CommandGroup heading={vocabulary.tags.length > 0 ? 'Not in your tags' : undefined}>
                  <CommandItem value={`create:${typed}`} onSelect={() => setCreating(typed)}>
                    <Plus aria-hidden />
                    <span className="truncate">Create “{typed}”</span>
                  </CommandItem>
                </CommandGroup>
              ) : null}

              {typed && problem && vocabulary.tags.length > 0 ? (
                <p className="text-destructive px-3 py-2 text-xs">{problem}</p>
              ) : null}

              {vocabulary.hasMore ? (
                <p className="text-muted-foreground px-3 py-2 text-xs">
                  Showing the first {vocabulary.tags.length}. Type to narrow the list.
                </p>
              ) : null}
            </>
          )}
        </CommandList>
      </Command>

      <div className="border-border flex justify-end border-t px-2 py-1.5">
        <Button variant="ghost" size="sm" onClick={onClose}>
          Done
        </Button>
      </div>
    </div>
  );
}

function TagOption({
  tag,
  applied,
  onSelect,
}: {
  tag: Tag;
  applied: boolean;
  onSelect: () => void;
}) {
  return (
    <CommandItem value={tag.id} onSelect={onSelect}>
      <span className={cn('size-2 shrink-0 rounded-full', TAG_STYLES[tag.color].dot)} aria-hidden />
      <span className="min-w-0 flex-1 truncate">{tag.name}</span>
      {applied ? (
        <>
          <Check className="text-primary" aria-hidden />
          <span className="sr-only">applied</span>
        </>
      ) : null}
    </CommandItem>
  );
}

// ---------------------------------------------------------------------------

function NewTagForm({
  initialName,
  messageId,
  onBack,
  onDone,
}: {
  initialName: string;
  messageId: string;
  onBack: () => void;
  onDone: () => void;
}) {
  const { tagging } = useAnalysis();
  const create = useCreateTag();
  const [color, setColor] = React.useState<TagColor>('SLATE');
  const [resolving, setResolving] = React.useState(false);

  const name = initialName.trim();
  const taken = isTagNameTaken(create.error);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (create.isPending) return;
    try {
      const tag = await create.mutateAsync({ name, color });
      tagging.toggle(messageId, tag);
      onDone();
    } catch {
      // `TAG_NAME_TAKEN` is explained below; anything else shows the message.
    }
  }

  /** The name is taken because the viewer already has it: find that tag and apply it. */
  async function applyExisting() {
    setResolving(true);
    try {
      const page = await fetchTags(name);
      const existing = page.items.find((tag) => tag.name.toLowerCase() === name.toLowerCase());
      if (existing) {
        tagging.toggle(messageId, existing);
        onDone();
      }
    } finally {
      setResolving(false);
    }
  }

  return (
    <form onSubmit={submit} className="border-border bg-surface/60 space-y-3 rounded-lg border p-3">
      <div className="flex items-center gap-2">
        <Button type="button" variant="ghost" size="icon" className="size-8" onClick={onBack}>
          <ArrowLeft aria-hidden />
          <span className="sr-only">Back to your tags</span>
        </Button>
        <p className="min-w-0 text-sm">
          New tag <span className="font-medium">“{name}”</span>
        </p>
      </div>

      <fieldset className="space-y-2">
        <legend className="text-muted-foreground text-xs">
          Colour — it helps you find the tag again; the name is what it means.
        </legend>
        <div role="radiogroup" aria-label="Tag colour" className="flex flex-wrap gap-2">
          {TAG_COLOR_ORDER.map((option) => {
            const selected = option === color;
            return (
              <button
                key={option}
                type="button"
                role="radio"
                aria-checked={selected}
                aria-label={TAG_TOKENS[option].label}
                onClick={() => setColor(option)}
                className={cn(
                  'focus-visible:ring-ring/60 flex size-7 items-center justify-center rounded-full border-2 transition-transform focus-visible:outline-none focus-visible:ring-2',
                  selected ? 'border-foreground scale-110' : 'border-transparent',
                )}
              >
                <span className={cn('size-4 rounded-full', TAG_STYLES[option].dot)} />
                {selected ? <span className="sr-only">selected</span> : null}
              </button>
            );
          })}
        </div>
      </fieldset>

      {create.isError ? (
        <Alert variant="destructive" className="items-start">
          <div className="space-y-2">
            <AlertDescription>
              {taken
                ? `You already have a tag called “${name}”.`
                : create.error instanceof ApiError
                  ? create.error.detailOrMessage
                  : 'The tag could not be created.'}
            </AlertDescription>
            {taken ? (
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => void applyExisting()}
                disabled={resolving}
              >
                {resolving ? <Loader2 className="animate-spin" aria-hidden /> : null}
                Use the existing tag
              </Button>
            ) : null}
          </div>
        </Alert>
      ) : null}

      <div className="flex justify-end gap-2">
        <Button type="button" variant="ghost" size="sm" onClick={onBack}>
          Cancel
        </Button>
        <Button type="submit" size="sm" disabled={create.isPending || taken}>
          {create.isPending ? <Loader2 className="animate-spin" aria-hidden /> : null}
          Create and apply
        </Button>
      </div>
    </form>
  );
}
