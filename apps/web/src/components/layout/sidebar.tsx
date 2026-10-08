'use client';

import { PanelLeftClose, PanelLeftOpen } from 'lucide-react';

import { Brand } from '@/components/layout/brand';
import { SidebarNav } from '@/components/layout/sidebar-nav';
import type { NavSection } from '@/components/layout/nav-config';
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip';
import { useUiStore } from '@/stores/ui-store-provider';
import { cn } from '@/lib/utils';

/**
 * The desktop sidebar.
 *
 * Collapsing narrows it to an icon rail rather than hiding it, because on a
 * wide screen the trade the user wants is *more canvas*, not *no navigation*.
 * The choice is stored in a cookie and read on the server (`lib/ui/sidebar`),
 * so the rail is already the right width in the first painted frame — a
 * `localStorage` preference can only be applied after hydration, which is
 * visible as a jump on every single page load.
 */
export function Sidebar({ sections }: { sections: NavSection[] }) {
  const collapsed = useUiStore((state) => state.sidebarCollapsed);
  const toggleSidebar = useUiStore((state) => state.toggleSidebar);

  return (
    <aside
      data-collapsed={collapsed || undefined}
      className={cn(
        'border-border bg-surface/40 ease-pulse hidden shrink-0 flex-col border-r transition-[width] duration-300 lg:flex',
        collapsed ? 'w-[4.5rem]' : 'w-64',
      )}
    >
      <div
        className={cn(
          'border-border flex h-14 shrink-0 items-center border-b px-4',
          collapsed && 'justify-center px-0',
        )}
      >
        <Brand showName={!collapsed} />
      </div>

      <div className={cn('relative flex-1 overflow-y-auto py-4', collapsed ? 'px-3' : 'px-3')}>
        <SidebarNav sections={sections} collapsed={collapsed} />
      </div>

      <div className={cn('border-border border-t p-3', collapsed && 'flex justify-center')}>
        <Tooltip>
          <TooltipTrigger asChild>
            <button
              type="button"
              onClick={toggleSidebar}
              aria-expanded={!collapsed}
              // The visible word stays "Collapse" for a stable target, but the
              // accessible name has to describe what the button will *do*, and
              // that reverses with the state.
              aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
              className={cn(
                'text-muted-foreground hover:bg-accent/60 hover:text-foreground focus-visible:ring-ring/40 ease-pulse flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2',
                collapsed ? 'justify-center px-0' : 'w-full',
              )}
            >
              {collapsed ? (
                <PanelLeftOpen className="size-4" aria-hidden />
              ) : (
                <PanelLeftClose className="size-4" aria-hidden />
              )}
              <span className={cn(collapsed && 'sr-only')}>Collapse</span>
            </button>
          </TooltipTrigger>
          <TooltipContent side="right">
            {collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          </TooltipContent>
        </Tooltip>
      </div>
    </aside>
  );
}
