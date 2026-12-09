import { Cloud, CloudRain, CloudSun, Sun, ThermometerSun, type LucideIcon } from 'lucide-react';

import type { WeatherDay } from '@/api/travel';
import { Badge } from '@/ui';
import { formatDate } from '@/lib/format';

import { rainChance, type WeatherView } from '../model/weather';
import { Panel } from '../parts/Panel';

interface WeatherStripProps {
  weather: WeatherView | null;
  className?: string;
}

/** Only the rain chance, never a made-up sky: with no figure the thermometer stands in. */
function iconFor(day: WeatherDay): LucideIcon {
  const rain = rainChance(day);
  if (rain === null) return ThermometerSun;
  if (rain >= 60) return CloudRain;
  if (rain >= 30) return Cloud;
  if (rain >= 15) return CloudSun;
  return Sun;
}

export function WeatherStrip({ weather, className }: WeatherStripProps) {
  if (!weather) {
    return (
      <Panel icon={CloudSun} eyebrow="What to pack for" title="Weather" className={className}>
        <p data-testid="weather-empty" className="rounded-lg border border-dashed border-line/25 bg-surface-2/40 p-5 text-sm leading-6 text-fg-2">
          No weather data came back for these dates.
        </p>
      </Panel>
    );
  }

  const low = Math.min(...weather.days.map((d) => d.temp_min_c));
  const high = Math.max(...weather.days.map((d) => d.temp_max_c));
  const span = Math.max(1, high - low);

  return (
    <Panel
      icon={CloudSun}
      eyebrow="What to pack for"
      title="Weather"
      className={className}
      aside={
        <Badge tone={weather.kind === 'forecast' ? 'success' : 'neutral'} data-testid="weather-kind">
          {weather.kind === 'forecast' ? 'Forecast' : weather.kind === 'mixed' ? 'Part forecast' : 'Typical conditions'}
        </Badge>
      }
    >
      <p data-testid="weather-label" className="-mt-2 mb-4 max-w-2xl text-sm leading-6 text-fg-2">
        {weather.label}
      </p>
      <ul
        className="no-scrollbar -mx-5 flex snap-x gap-3 overflow-x-auto px-5 pb-1 sm:mx-0 sm:grid sm:grid-cols-3 sm:overflow-visible sm:px-0 sm:pb-0 lg:grid-cols-[repeat(auto-fit,minmax(8.5rem,1fr))]"
        tabIndex={0}
        aria-label="Weather by day, scrolls sideways on a phone"
      >
        {weather.days.map((day) => {
          const Icon = iconFor(day);
          const rain = rainChance(day);
          const left = ((day.temp_min_c - low) / span) * 100;
          const width = Math.max(8, ((day.temp_max_c - day.temp_min_c) / span) * 100);
          return (
            <li key={day.date} className="flex min-w-[9.25rem] shrink-0 snap-start flex-col gap-3 rounded-lg border border-line/15 bg-surface-2/50 p-3.5 sm:min-w-0">
              <div className="flex items-center justify-between gap-2">
                <p className="font-mono text-2xs uppercase tracking-wider text-fg-3">{formatDate(day.date, 'weekday')}</p>
                <Icon className="h-4 w-4 text-fg-3" aria-hidden />
              </div>
              <p className="tabular font-display text-3xl font-medium leading-none tracking-tight text-fg">
                {Math.round(day.temp_max_c)}°
                <span className="ml-1.5 text-lg text-fg-3">{Math.round(day.temp_min_c)}°</span>
              </p>
              <div className="h-1.5 w-full rounded-full bg-surface-3" aria-hidden>
                <div
                  className="h-full rounded-full bg-brand-gradient"
                  style={{ marginLeft: `${left}%`, width: `${Math.min(100 - left, width)}%` }}
                />
              </div>
              <div className="flex items-center justify-between text-xs text-fg-3">
                <span>{day.is_forecast ? 'Forecast' : 'Typical'}</span>
                {rain !== null ? (
                  <span className="tabular inline-flex items-center gap-1 text-sky">
                    <CloudRain className="h-3.5 w-3.5" aria-hidden />
                    Rain {rain}%
                  </span>
                ) : null}
              </div>
            </li>
          );
        })}
      </ul>
    </Panel>
  );
}
