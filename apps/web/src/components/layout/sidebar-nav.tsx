'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';

import { isActivePath, type NavSection } from '@/components/layout/nav-config';
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip';
import { cn } from '@/lib/utils';

/**
 * The navigation list, shared by the desktop sidebar and the mobile drawer.
 *
 * One component for both so the two can never disagree about what exists, what
 * is active, or what a destination is called.
 *
 * Destinations a later module fills in are shown rather than hidden, and they
 * lead to a real page that says which module delivers them. Hiding them would
 * make the product look smaller than it is; greying them out would make them
 * look broken. Naming the module is honest and, during a two-semester build, is
 * the single most useful thing the navigation can tell you.
 */
interface SidebarNavProps {
  sections: NavSection[];
  collapsed?: boolean;
  onNavigate?: () => void;
}

export function SidebarNav({ sections, collapsed = false, onNavigate }: SidebarNavProps) {
  const pathname = usePathname();

  return (
    <nav aria-label="Main" className="flex flex-col gap-6">
      {sections.map((section) => (
        <div key={section.id} className="space-y-1">
          {collapsed ? (
            // The heading still exists for assistive technology; only the
            // rendering changes when the rail narrows.
            <span className="sr-only">{section.label}</span>
          ) : (
            <p className="text-muted-foreground px-3 pb-1 text-[11px] font-medium uppercase tracking-wider">
              {section.label}
            </p>
          )}

          {section.items.map((item) => {
            const active = isActivePath(pathname, item.href);
            const Icon = item.icon;

            const link = (
              <Link
                href={item.href}
                onClick={onNavigate}
                aria-current={active ? 'page' : undefined}
                className={cn(
                  'ease-pulse group relative flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition-colors duration-150',
                  'focus-visible:ring-ring/40 focus-visible:outline-none focus-visible:ring-2',
                  active
                    ? 'bg-primary/10 text-foreground font-medium'
                    : 'text-muted-foreground hover:bg-accent/60 hover:text-foreground',
                  collapsed && 'justify-center px-0',
                )}
              >
                {/* The active marker is a shape, not only a colour. */}
                <span
                  aria-hidden
                  className={cn(
                    'bg-primary absolute left-0 top-1/2 h-5 w-0.5 -translate-y-1/2 rounded-r-full transition-opacity',
                    active ? 'opacity-100' : 'opacity-0',
                  )}
                />
                <Icon className={cn('size-4 shrink-0', active && 'text-primary')} aria-hidden />

                {collapsed ? (
                  <span className="sr-only">{item.label}</span>
                ) : (
                  <>
                    <span className="truncate">{item.label}</span>
                    {item.status === 'planned' ? (
                      <span
                        className="text-muted-foreground border-border ml-auto shrink-0 rounded border px-1.5 py-0.5 text-[10px] font-medium"
                        title={`Delivered in ${item.module}`}
                      >
                        {item.module?.replace('Module ', 'M')}
                      </span>
                    ) : null}
                  </>
                )}
              </Link>
            );

            // Collapsed, the icon is the only label, so it needs an accessible
            // and a visible one. The tooltip supplies the visible half.
            return collapsed ? (
              <Tooltip key={item.href}>
                <TooltipTrigger asChild>{link}</TooltipTrigger>
                <TooltipContent side="right">
                  {item.label}
                  {item.status === 'planned' ? (
                    <span className="text-muted-foreground"> · {item.module}</span>
                  ) : null}
                </TooltipContent>
              </Tooltip>
            ) : (
              <div key={item.href}>{link}</div>
            );
          })}
        </div>
      ))}
    </nav>
  );
}
