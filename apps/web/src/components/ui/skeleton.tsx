import { cn } from '@/lib/utils';

/** Loading placeholder. Shaped like the content it stands in for, never a spinner. */
function Skeleton({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      aria-hidden
      className={cn('bg-muted relative overflow-hidden rounded-md', className)}
      {...props}
    >
      <div className="animate-shimmer absolute inset-0 -translate-x-full bg-gradient-to-r from-transparent via-white/5 to-transparent" />
    </div>
  );
}

export { Skeleton };
