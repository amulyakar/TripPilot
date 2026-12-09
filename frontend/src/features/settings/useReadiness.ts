import { useQuery } from '@tanstack/react-query';

import { api } from '@/api/client';

/** `GET /health/ready`. Booleans only: the server never sends a key. */
export interface Readiness {
  status: string;
  mongodb: boolean;
  providers: Record<string, boolean>;
  sandbox_only: boolean;
  auto_book: boolean;
  booking_available: boolean;
}

export const readinessKey = ['health', 'ready'] as const;

export function useReadiness() {
  return useQuery({
    queryKey: readinessKey,
    queryFn: async (): Promise<Readiness> => {
      const { data } = await api.get<Partial<Readiness>>('/health/ready');
      return {
        status: data.status ?? 'unknown',
        mongodb: Boolean(data.mongodb),
        providers: data.providers ?? {},
        sandbox_only: data.sandbox_only ?? true,
        auto_book: Boolean(data.auto_book),
        booking_available: Boolean(data.booking_available),
      };
    },
  });
}
