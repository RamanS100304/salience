'use client';

import { Brand } from '@/components/layout/brand';
import type { NavSection } from '@/components/layout/nav-config';
import { SidebarNav } from '@/components/layout/sidebar-nav';
import { Sheet, SheetContent, SheetDescription, SheetTitle } from '@/components/ui/sheet';
import { useUiStore } from '@/stores/ui-store-provider';

/**
 * Navigation on a phone.
 *
 * The same `SidebarNav`, in a drawer. It closes on navigation — a drawer left
 * open over the page you just asked for is the most common mobile navigation
 * bug, and the fix is one callback.
 */
export function MobileNav({ sections }: { sections: NavSection[] }) {
  const open = useUiStore((state) => state.mobileNavOpen);
  const setOpen = useUiStore((state) => state.setMobileNavOpen);

  return (
    <Sheet open={open} onOpenChange={setOpen}>
      <SheetContent side="left" className="p-0">
        <SheetTitle className="sr-only">Navigation</SheetTitle>
        <SheetDescription className="sr-only">
          Move between the sections of Salience.
        </SheetDescription>

        <div className="border-border flex h-14 shrink-0 items-center border-b px-4">
          <Brand />
        </div>

        <div className="relative flex-1 overflow-y-auto px-3 py-4">
          <SidebarNav sections={sections} onNavigate={() => setOpen(false)} />
        </div>
      </SheetContent>
    </Sheet>
  );
}
