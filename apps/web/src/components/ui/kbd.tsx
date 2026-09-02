import { cn } from '@/lib/utils';

/**
 * A keyboard key, rendered as one.
 *
 * `<kbd>` is the correct element and it carries the meaning; the styling only
 * makes it look like the key it names. Shortcut hints are shown wherever a
 * shortcut exists, because a shortcut nobody can discover is a shortcut nobody
 * uses.
 */
export function Kbd({ children, className }: { children: React.ReactNode; className?: string }) {
  return (
    <kbd
      className={cn(
        'border-border bg-surface text-muted-foreground inline-flex h-5 min-w-5 items-center justify-center rounded border px-1.5 font-sans text-[11px] font-medium',
        className,
      )}
    >
      {children}
    </kbd>
  );
}
