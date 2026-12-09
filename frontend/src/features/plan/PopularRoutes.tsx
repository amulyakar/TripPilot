import { ArrowRight } from 'lucide-react';
import { memo } from 'react';

import { POPULAR_CITIES } from '@/lib/destinations';
import { DestinationArt } from '@/ui';

import { usePopularRoutes } from './destinations';
import { Reveal } from './Reveal';
import type { PopularRoute } from './tripForm';

function airportCode(city: string, known?: string): string {
  return known ?? POPULAR_CITIES.find((entry) => entry.city === city)?.iata ?? city.slice(0, 3).toUpperCase();
}

interface PopularRoutesProps {
  onChoose: (route: PopularRoute) => void;
  /** The person's home city, when their profile has one: routes then start there. */
  home?: { city: string; iata?: string } | null;
}

/** Four routes that fill the composer: a quick way in, and a look at the art. */
export const PopularRoutes = memo(function PopularRoutes({ onChoose, home = null }: PopularRoutesProps) {
  const routes = usePopularRoutes(home);
  return (
    <section aria-labelledby="popular-routes-title" className="flex h-full flex-col">
      <div className="mb-4 flex items-end justify-between gap-4">
        <div>
          <h2 id="popular-routes-title" className="font-display text-2xl font-medium leading-tight text-fg">
            Popular routes
          </h2>
          <p className="mt-1 text-sm text-fg-3">Pick one to start the form. Dates and budget stay yours.</p>
        </div>
      </div>

      <ul className="grid flex-1 gap-4 sm:grid-cols-2">
        {routes.map((route, index) => (
          <Reveal as="li" key={`${route.origin}-${route.destination}`} index={index} className="min-w-0">
            <button
              type="button"
              onClick={() => onChoose(route)}
              aria-label={`Plan a trip from ${route.origin} to ${route.destination}`}
              className="group relative block h-full min-h-[11.5rem] w-full overflow-hidden rounded-lg text-left shadow-card ring-1 ring-line/15 transition-[transform,box-shadow] duration-300 ease-soft hover:-translate-y-0.5 hover:shadow-pop active:translate-y-0"
            >
              <DestinationArt
                city={route.destination}
                interests={route.interests}
                className="absolute inset-0 h-full w-full"
              />
              {/* A scrim keeps white text readable on the lightest palettes. */}
              <span aria-hidden className="absolute inset-0 bg-gradient-to-t from-black/55 via-black/10 to-transparent" />
              <span className="relative flex h-full min-h-[11.5rem] flex-col justify-between p-4 text-white">
                <span className="inline-flex w-fit items-center gap-1.5 rounded-full bg-black/30 px-2.5 py-1 font-mono text-2xs uppercase tracking-[0.14em] backdrop-blur-sm">
                  {airportCode(route.origin, route.originCode)}
                  <ArrowRight aria-hidden className="h-3 w-3" />
                  {airportCode(route.destination, route.destinationCode)}
                </span>
                <span className="flex items-end justify-between gap-3">
                  <span className="min-w-0">
                    <span className="block font-display text-2xl font-medium leading-tight">
                      {route.origin} to {route.destination}
                    </span>
                    <span className="mt-0.5 block truncate text-[13px] text-white/85">{route.tagline}</span>
                  </span>
                  <span
                    aria-hidden
                    className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-white/15 backdrop-blur-sm transition-[background-color,transform] duration-300 ease-soft group-hover:translate-x-0.5 group-hover:bg-white/25"
                  >
                    <ArrowRight className="h-4 w-4" />
                  </span>
                </span>
              </span>
            </button>
          </Reveal>
        ))}
      </ul>
    </section>
  );
});
