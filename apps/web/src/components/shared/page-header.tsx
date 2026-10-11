import { cn } from '@/lib/utils';

/**
 * The heading block every page in the shell starts with.
 *
 * One component rather than a hand-written `<h1>` per page, because the spacing
 * between a title, its explanation, and its actions is the thing that makes a
 * set of pages feel like one product. It also guarantees exactly one `<h1>` per
 * page, which is what a screen reader uses to answer "where am I".
 */
interface PageHeaderProps {
  title: string;
  /** One sentence on what this page is for. Shown under the title. */
  description?: React.ReactNode;
  /** Small label above the title — a section, a status, a module name. */
  eyebrow?: React.ReactNode;
  /** Primary and secondary controls, right-aligned on wide viewports. */
  actions?: React.ReactNode;
  className?: string;
}

export function PageHeader({ title, description, eyebrow, actions, className }: PageHeaderProps) {
  return (
    <div className={cn('flex flex-wrap items-start justify-between gap-4', className)}>
      <div className="min-w-0 space-y-2">
        {eyebrow ? <div className="flex items-center gap-2">{eyebrow}</div> : null}
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {description ? (
          <p className="text-muted-foreground max-w-2xl text-sm leading-relaxed">{description}</p>
        ) : null}
      </div>

      {actions ? <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div> : null}
    </div>
  );
}
