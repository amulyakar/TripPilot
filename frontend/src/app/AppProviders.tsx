import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import axios from 'axios';
import { useState, type ReactNode } from 'react';

import { AuthProvider } from '@/auth/AuthContext';
import { TooltipProvider } from '@/ui/Overlays';
import { Toaster } from '@/ui/Toaster';
import { useTheme } from '@/ui/brand/useTheme';

function makeQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 30_000,
        refetchOnWindowFocus: false,
        // Retry network blips and 5xx once; never retry a 4xx (it will not change).
        retry: (failureCount, error) => {
          const status = axios.isAxiosError(error) ? error.response?.status : undefined;
          if (status && status >= 400 && status < 500) return false;
          return failureCount < 1;
        },
      },
    },
  });
}

/** Query client, session, tooltips, toasts and the theme (applied by importing the store). */
export function AppProviders({ children }: { children: ReactNode }) {
  const [client] = useState(makeQueryClient);
  // Reading the theme mounts the store and applies data-theme on <html>.
  useTheme();
  return (
    <QueryClientProvider client={client}>
      <AuthProvider>
        <TooltipProvider>
          {children}
          <Toaster />
        </TooltipProvider>
      </AuthProvider>
    </QueryClientProvider>
  );
}
