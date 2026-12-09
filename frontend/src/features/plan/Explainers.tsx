import { Link2, PenLine, ShieldCheck, Ticket, Workflow } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import { memo } from 'react';

import { cn } from '@/lib/cn';
import { Card } from '@/ui';

import { Reveal } from './Reveal';

const STEPS: { icon: LucideIcon; title: string; body: string }[] = [
  {
    icon: PenLine,
    title: 'Say where and when',
    body: 'Cities, dates, travellers and a budget. Or describe the trip in your own words and we will read it.',
  },
  {
    icon: Workflow,
    title: 'Watch eight steps run',
    body: 'Flights, hotels and places are searched side by side, then one itinerary is built around your budget.',
  },
  {
    icon: ShieldCheck,
    title: 'Checked, then booked as a test',
    body: 'Plain code re-adds every total and checks every source. The booking is a sandbox: no money moves.',
  },
];

/** Three steps, numbered like gates, joined by a dotted line on wide screens. */
export const HowItWorks = memo(function HowItWorks() {
  return (
    <section aria-labelledby="how-title">
      <div className="mb-5">
        <h2 id="how-title" className="font-display text-2xl font-medium leading-tight text-fg">
          How it works
        </h2>
        <p className="mt-1 text-sm text-fg-3">From a sentence to a checked plan, in the open.</p>
      </div>

      <ol className="relative grid gap-4 md:grid-cols-3">
        {STEPS.map((step, index) => (
          <Reveal as="li" key={step.title} index={index} className="relative">
            <Card variant="flat" className="h-full p-5">
              <div className="flex items-start justify-between gap-4">
                <span className="grid h-11 w-11 place-items-center rounded-full bg-brand/15 text-brand">
                  <step.icon aria-hidden className="h-5 w-5" />
                </span>
                <span
                  aria-hidden
                  className="font-display text-5xl font-medium leading-none tabular text-fg/[0.12]"
                >
                  {String(index + 1).padStart(2, '0')}
                </span>
              </div>
              <h3 className="mt-4 font-display text-xl font-medium leading-snug text-fg">
                <span className="sr-only">Step {index + 1}: </span>
                {step.title}
              </h3>
              <p className="mt-1.5 text-sm leading-6 text-fg-2">{step.body}</p>
            </Card>
            {index < STEPS.length - 1 && (
              <span
                aria-hidden
                className="absolute -right-[1.1rem] top-[2.6rem] hidden h-px w-4 bg-[linear-gradient(to_right,rgb(var(--line)/0.5)_50%,transparent_0)] bg-[length:6px_1px] md:block"
              />
            )}
          </Reveal>
        ))}
      </ol>
    </section>
  );
});

const TRUST: { icon: LucideIcon; tone: string; title: string; body: string }[] = [
  {
    icon: Ticket,
    tone: 'bg-brand/15 text-brand',
    title: 'Test bookings, no money moves',
    body: 'Flights and hotel are booked in provider sandboxes.',
  },
  {
    icon: Link2,
    tone: 'bg-sky/15 text-sky',
    title: 'Every price cited',
    body: 'Each figure links to the page it came from.',
  },
  {
    icon: ShieldCheck,
    tone: 'bg-teal/15 text-teal',
    title: 'Checked by code',
    body: 'Every total is re-added and every source checked by plain code, on every run.',
  },
];

/** Three promises, said once, quietly. */
export const TrustStrip = memo(function TrustStrip() {
  return (
    <Reveal>
      <section
        aria-label="What you can rely on"
        className="grid divide-y divide-line/15 rounded-lg border border-line/15 bg-surface/70 md:grid-cols-3 md:divide-x md:divide-y-0"
      >
        {TRUST.map((item) => (
          <div key={item.title} className="flex items-start gap-3.5 p-5">
            <span className={cn('grid h-10 w-10 shrink-0 place-items-center rounded-full', item.tone)}>
              <item.icon aria-hidden className="h-[1.15rem] w-[1.15rem]" />
            </span>
            <div className="min-w-0">
              <h3 className="text-sm font-semibold leading-5 text-fg">{item.title}</h3>
              <p className="mt-0.5 text-[13px] leading-5 text-fg-2">{item.body}</p>
            </div>
          </div>
        ))}
      </section>
    </Reveal>
  );
});
