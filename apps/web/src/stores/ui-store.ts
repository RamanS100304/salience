'use client';

import { createStore } from 'zustand';

import { writeSidebarCookie } from '@/lib/ui/sidebar';

/**
 * Interface state for the application shell.
 *
 * Zustand holds *UI* state only — never server data (frontend invariant 2).
 * What lives here is the shape of the chrome: is the sidebar collapsed, is the
 * mobile drawer open, is the command palette open. None of it is fetched, none
 * of it is authoritative, and losing it costs the user nothing.
 *
 * The store is created per request rather than at module scope. A module-level
 * store is a singleton in the Node process, which on a server render is shared
 * by every concurrent user — one person's open drawer becomes another person's
 * initial state. `UiStoreProvider` instantiates one per React tree instead.
 */

export interface UiState {
  sidebarCollapsed: boolean;
  mobileNavOpen: boolean;
  commandPaletteOpen: boolean;
  /**
   * Whether "Technical details" is open in the message inspector. Kept here
   * rather than in the inspector, whose body is remounted for every message:
   * someone reading the confidences while stepping through a conversation with
   * J and K should not have to reopen the section on each one.
   */
  technicalDetailsOpen: boolean;

  toggleSidebar: () => void;
  setSidebarCollapsed: (collapsed: boolean) => void;
  setMobileNavOpen: (open: boolean) => void;
  setCommandPaletteOpen: (open: boolean) => void;
  toggleCommandPalette: () => void;
  setTechnicalDetailsOpen: (open: boolean) => void;
}

export interface UiStoreInit {
  /** Read from the sidebar cookie on the server, so the first paint is correct. */
  sidebarCollapsed: boolean;
}

export type UiStoreApi = ReturnType<typeof createUiStore>;

export function createUiStore(init: UiStoreInit) {
  return createStore<UiState>()((set, get) => ({
    sidebarCollapsed: init.sidebarCollapsed,
    mobileNavOpen: false,
    commandPaletteOpen: false,
    technicalDetailsOpen: false,

    setSidebarCollapsed: (collapsed) => {
      // Written back immediately so a reload renders the same layout on the
      // server. The cookie is the source of truth; this store is the session's
      // working copy of it.
      writeSidebarCookie(collapsed);
      set({ sidebarCollapsed: collapsed });
    },

    toggleSidebar: () => {
      get().setSidebarCollapsed(!get().sidebarCollapsed);
    },

    setMobileNavOpen: (open) => set({ mobileNavOpen: open }),

    setCommandPaletteOpen: (open) => set({ commandPaletteOpen: open }),

    toggleCommandPalette: () => set({ commandPaletteOpen: !get().commandPaletteOpen }),

    setTechnicalDetailsOpen: (open) => set({ technicalDetailsOpen: open }),
  }));
}
