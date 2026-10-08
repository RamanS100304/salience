import { Compass, MousePointerClick, SearchX } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';

import { InspectorNotice } from './inspector-notice';

/**
 * What the inspector shows when there is no turn to show.
 *
 * Three honest reasons, each its own state: nothing is selected, the selected
 * turn is still being found, and the selected turn does not exist. Collapsing
 * them into one blank pane would make "loading" look like "gone".
 */
export function InspectorIdle() {
  return (
    <div className="flex flex-1 flex-col items-center justify-center gap-3 px-6 py-16 text-center">
      <span className="border-border bg-surface flex size-11 items-center justify-center rounded-xl border">
        <MousePointerClick className="text-muted-foreground size-5" aria-hidden />
      </span>
      <div className="space-y-1">
        <p className="text-sm font-medium">Select a message</p>
        <p className="text-muted-foreground max-w-[18rem] text-sm leading-relaxed">
          Choose a message in the transcript to see its analysis, the words behind it, and any notes
          and tags. <span className="whitespace-nowrap">Press J or K</span> to move between
          messages.
        </p>
      </div>
    </div>
  );
}

export function InspectorFinding({ sequence }: { sequence: number }) {
  return (
    <div role="status" aria-label={`Finding message ${sequence}`} className="space-y-4 px-4 py-4">
      <div className="flex items-center gap-2 text-sm">
        <Compass className="text-muted-foreground size-4 animate-pulse" aria-hidden />
        Finding message {sequence}…
      </div>
      <Skeleton className="h-24 rounded-lg" />
      <Skeleton className="h-32 rounded-lg" />
    </div>
  );
}

export function InspectorMissing({ sequence, onClear }: { sequence: number; onClear: () => void }) {
  return (
    <div className="px-4 py-4">
      <InspectorNotice
        icon={SearchX}
        title={`Message ${sequence} is not in this conversation`}
        action={
          <Button size="sm" variant="outline" onClick={onClear}>
            Clear selection
          </Button>
        }
      >
        <p>It may have been deleted, or the link may be for a different conversation.</p>
      </InspectorNotice>
    </div>
  );
}
