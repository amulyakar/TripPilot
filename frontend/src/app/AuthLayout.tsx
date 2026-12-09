import { ShieldCheck } from 'lucide-react';
import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';

import { Logo } from '@/ui/brand/Logo';
import { ThemeToggle } from '@/ui/brand/ThemeToggle';
import { RouteLine } from '@/ui/travel/RouteLine';

const PROMISES = ['Test bookings, no money moves', 'Every price cited', 'Checked by code'];

export interface AuthLayoutProps {
  title: string;
  subtitle: string;
  children: ReactNode;
  footer?: ReactNode;
}

/**
 * Login and register frame: brand art on the left (desktop), the form on the right.
 * On a phone the art collapses to a compact header.
 */
export function AuthLayout({ title, subtitle, children, footer }: AuthLayoutProps) {
  return (
    <div className="grid min-h-screen bg-bg lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
      {/* Brand art */}
      <aside className="relative hidden overflow-hidden border-r border-line/10 bg-horizon lg:flex lg:flex-col lg:justify-between lg:p-12 xl:p-16">
        <div className="grain pointer-events-none absolute inset-0" aria-hidden />
        <Link to="/" aria-label="TripPilot, home" className="relative w-fit rounded-md">
          <Logo size={34} />
        </Link>

        <div className="relative max-w-xl">
          <p className="mb-5 font-mono text-2xs font-medium uppercase tracking-[0.2em] text-brand">Now boarding</p>
          <h2 className="font-display-soft text-[56px] font-medium leading-[1.04] text-fg xl:text-[64px]">
            Say where.
            <br />
            <span className="text-gradient">We handle the rest.</span>
          </h2>
          <p className="mt-6 max-w-md text-base leading-7 text-fg-2">
            Flights, a hotel, a day-by-day plan and a sandbox booking, built in under a minute and checked line by
            line.
          </p>

          <div className="mt-10 max-w-md animate-float rounded-xl border border-line/15 bg-surface/60 p-6 shadow-pop backdrop-blur-md">
            <RouteLine
              from="DEL"
              to="GOI"
              fromLabel="Delhi"
              toLabel="Goa"
              duration="2h 25m"
              stops={0}
              animated
              size="lg"
            />
          </div>
        </div>

        <ul className="relative flex flex-wrap gap-x-6 gap-y-2 text-[13px] text-fg-2">
          {PROMISES.map((promise) => (
            <li key={promise} className="flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-teal" aria-hidden />
              {promise}
            </li>
          ))}
        </ul>
      </aside>

      {/* Form */}
      <main className="relative flex min-h-screen flex-col px-4 py-6 sm:px-8">
        <div className="pointer-events-none absolute inset-0 bg-horizon opacity-60 lg:hidden" aria-hidden />
        <header className="relative flex items-center justify-between">
          <Link to="/" aria-label="TripPilot, home" className="rounded-md lg:invisible">
            <Logo size={30} />
          </Link>
          <ThemeToggle />
        </header>
        <div className="relative mx-auto flex w-full max-w-[400px] flex-1 flex-col justify-center py-10">
          <h1 className="font-display text-[34px] font-medium leading-[1.1] tracking-tight text-fg md:text-[40px]">
            {title}
          </h1>
          <p className="mt-3 text-base leading-7 text-fg-2">{subtitle}</p>
          <div className="mt-8">{children}</div>
          {footer ? <div className="mt-8 text-sm text-fg-2">{footer}</div> : null}
        </div>
      </main>
    </div>
  );
}
