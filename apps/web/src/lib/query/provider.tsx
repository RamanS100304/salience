'use client';

import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { useState } from 'react';

import { ApiError } from '@/lib/api/problem';

/**
 * React Query provider.
 *
 * The client is created inside component state rather than at module scope: a
 * module-level client is shared across requests on the server, which leaks one
 * user's cached data into another user's render.
 *
 * React Query owns *server state that the client interacts with* — filtering,
 * infinite scrolling, polling. First paint still comes from a Server Component
 * (§8.1), so this cache starts warm rather than empty.
 */
export function QueryProvider({ children }: { children: React.ReactNode }) {
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 30_000,
            gcTime: 5 * 60_000,
            refetchOnWindowFocus: false,
            retry: (failureCount, error) => {
              // Retrying a 403 just produces three 403s.
              if (error instanceof ApiError && !error.isRetryable) return false;
              return failureCount < 2;
            },
          },
          mutations: { retry: false },
        },
      }),
  );

  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}
