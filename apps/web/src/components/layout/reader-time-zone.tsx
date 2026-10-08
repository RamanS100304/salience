'use client';

import { createContext, useContext } from 'react';

/**
 * The zone every client component draws a timestamp in (see `resolveReaderZone`).
 *
 * Read on the server in the shell's layout and provided here, so the text a
 * client component renders on the server is the text it renders in the
 * browser. When `TimeZoneSync` corrects the cookie it refreshes the route, the
 * layout reads the new zone, and every time on the page moves with it.
 */
const ReaderTimeZoneContext = createContext<string>('UTC');

export function ReaderTimeZoneProvider({
  zone,
  children,
}: {
  zone: string;
  children: React.ReactNode;
}) {
  return <ReaderTimeZoneContext.Provider value={zone}>{children}</ReaderTimeZoneContext.Provider>;
}

export function useReaderTimeZone(): string {
  return useContext(ReaderTimeZoneContext);
}
