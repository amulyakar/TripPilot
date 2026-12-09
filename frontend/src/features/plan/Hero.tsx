import { useReducedMotion } from 'motion/react';

import { cn } from '@/lib/cn';
import { firstName } from '@/lib/format';

/** "Good morning" and friends, from the viewer's own clock. */
export function greetingFor(hour: number): string {
  if (hour < 5) return 'Up late';
  if (hour < 12) return 'Good morning';
  if (hour < 17) return 'Good afternoon';
  return 'Good evening';
}

/**
 * The route the paper plane drifts along: a long arc that crests above the
 * greeting and never crosses the text.
 */
const ARC = 'M-20 300 C 300 -20, 1100 -40, 1460 260';

/**
 * The hero's sky: the theme's horizon gradient, a low sun, rings that read like
 * a flight-radar sweep, and a dotted route with a small plane drifting along
 * it. Pure decoration, hidden from assistive tech, and the plane parks itself
 * under `prefers-reduced-motion`.
 */
export function HeroBackdrop({ className }: { className?: string }) {
  const reduced = useReducedMotion();
  return (
    <div
      aria-hidden
      className={cn(
        'pointer-events-none absolute inset-x-0 top-0 -z-10 h-[36rem] overflow-hidden',
        '[mask-image:linear-gradient(to_bottom,black_62%,transparent)]',
        className,
      )}
    >
      <div className="absolute inset-0 bg-horizon" />
      <div className="absolute left-1/2 top-[19rem] h-[40rem] w-[40rem] -translate-x-1/2 rounded-full bg-[radial-gradient(closest-side,rgb(var(--brand)/0.32),rgb(var(--brand-2)/0.12)_58%,transparent)] blur-2xl" />

      <svg
        className="absolute inset-0 h-full w-full"
        viewBox="0 0 1440 576"
        preserveAspectRatio="xMidYMin slice"
        fill="none"
      >
        {[300, 440, 580, 720, 860].map((r) => (
          <circle key={r} cx="720" cy="720" r={r} style={{ stroke: 'rgb(var(--line) / 0.13)' }} strokeWidth="1" />
        ))}
        {/* On a phone the greeting fills the sky, so the route and its plane step aside. */}
        <path
          d={ARC}
          strokeWidth="1.5"
          strokeLinecap="round"
          strokeDasharray="1 9"
          className="max-sm:hidden"
          style={{ stroke: 'rgb(var(--brand) / 0.7)' }}
        />
        {reduced ? (
          <g transform="translate(705 47) rotate(-2)" className="max-sm:hidden" style={{ fill: 'rgb(var(--brand))' }}>
            <path d="M13 0 L-10 -8 L-5 0 L-10 8 Z" />
          </g>
        ) : (
          <g className="max-sm:hidden" style={{ fill: 'rgb(var(--brand))' }}>
            <path d="M13 0 L-10 -8 L-5 0 L-10 8 Z" />
            <animateMotion dur="46s" repeatCount="indefinite" rotate="auto" path={ARC} />
            <animate
              attributeName="opacity"
              values="0;1;1;0"
              keyTimes="0;0.06;0.94;1"
              dur="46s"
              repeatCount="indefinite"
            />
          </g>
        )}
      </svg>

      <div className="grain absolute inset-0" />
    </div>
  );
}

interface HeroProps {
  name?: string | null;
  /** For tests: the hour the greeting is chosen from. */
  hour?: number;
}

export function Hero({ name, hour = new Date().getHours() }: HeroProps) {
  return (
    <header className="mx-auto max-w-3xl text-center">
      <p className="font-mono text-2xs uppercase tracking-[0.22em] text-fg-3 animate-fade-up">
        {greetingFor(hour)} <span aria-hidden>·</span> New trip
      </p>
      <h1
        id="plan-title"
        className="font-display-soft mt-4 animate-fade-up text-[2.75rem] font-medium leading-[1.04] text-fg [animation-delay:60ms] [word-spacing:0.06em] sm:text-6xl lg:text-[4rem]"
      >
        Where to next, <span className="text-gradient">{firstName(name)}</span>?
      </h1>
      <p className="mx-auto mt-5 max-w-xl animate-fade-up text-lg text-fg-2 [animation-delay:120ms]">
        Say where. We handle the rest.
      </p>
      <p className="mx-auto mt-1.5 max-w-xl animate-fade-up text-sm text-fg-3 [animation-delay:160ms]">
        Flights, a hotel and a day-by-day plan, every price cited and every total checked.
      </p>
    </header>
  );
}
