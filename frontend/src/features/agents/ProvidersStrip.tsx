import { Check, Minus } from 'lucide-react';

import { useReadiness } from '@/features/settings/useReadiness';
import { Badge, Card, Skeleton } from '@/ui';

import { PROVIDER_BLURBS } from './pipeline';

/**
 * "What each provider does": the five outside services TripPilot talks to, one
 * line each. Whether a key is set comes live from `GET /health/ready` (booleans
 * only); if that call fails the strip still explains the providers and just
 * leaves the status off.
 */
export function ProvidersStrip() {
  const readiness = useReadiness();
  const providers = readiness.data?.providers;

  return (
    <div>
      <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
        {PROVIDER_BLURBS.map((provider) => {
          const known = provider.key !== undefined && providers !== undefined && provider.key in providers;
          const on = known && provider.key ? Boolean(providers?.[provider.key]) : false;
          return (
            <li key={provider.name} data-provider={provider.key ?? 'open-meteo'}>
              <Card className="flex h-full flex-col gap-3 p-5">
                <p className="font-mono text-2xs uppercase tracking-wider text-fg-3">{provider.step}</p>
                <h3 className="font-display text-lg leading-tight text-fg">{provider.name}</h3>
                <p className="flex-1 text-sm text-fg-2">{provider.line}</p>
                <div className="min-h-6">
                  {provider.key === undefined ? (
                    <Badge tone="neutral" variant="outline">
                      No key needed
                    </Badge>
                  ) : readiness.isLoading ? (
                    <Skeleton className="h-6 w-24 rounded-full" />
                  ) : known ? (
                    <Badge
                      tone={on ? 'success' : 'warning'}
                      icon={on ? <Check aria-hidden className="size-3" /> : <Minus aria-hidden className="size-3" />}
                    >
                      {on ? 'Set up' : 'Not set up'}
                    </Badge>
                  ) : null}
                </div>
              </Card>
            </li>
          );
        })}
      </ul>
      {readiness.isError ? (
        <p className="mt-4 text-[13px] text-fg-3">Live provider status is not available right now.</p>
      ) : (
        <p className="mt-4 text-[13px] text-fg-3">
          Status shows whether a key is configured, nothing more. The server never sends the keys, and a provider that
          is down becomes a warning on its step rather than a failed trip.
        </p>
      )}
    </div>
  );
}
