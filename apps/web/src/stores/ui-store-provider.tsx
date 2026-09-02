'use client';

import { createContext, useContext, useRef } from 'react';
import { useStore } from 'zustand';

import { createUiStore, type UiState, type UiStoreApi, type UiStoreInit } from '@/stores/ui-store';

const UiStoreContext = createContext<UiStoreApi | null>(null);

/**
 * Scopes one UI store to one React tree.
 *
 * `useRef` rather than `useState`: the store must be created exactly once per
 * mount, and it is never replaced, so there is no reason to schedule a render
 * when it appears.
 */
export function UiStoreProvider({
  children,
  ...init
}: UiStoreInit & { children: React.ReactNode }) {
  const storeRef = useRef<UiStoreApi | null>(null);
  storeRef.current ??= createUiStore(init);

  return <UiStoreContext.Provider value={storeRef.current}>{children}</UiStoreContext.Provider>;
}

/**
 * Read a slice of shell state.
 *
 * Selector-based by design: a component that only cares about
 * `commandPaletteOpen` must not re-render when the sidebar collapses.
 */
export function useUiStore<T>(selector: (state: UiState) => T): T {
  const store = useContext(UiStoreContext);
  if (!store) {
    throw new Error(
      'useUiStore must be used inside <UiStoreProvider>. It is mounted by the application shell.',
    );
  }
  return useStore(store, selector);
}
