import type { ReactNode } from 'react';

import { GuaranteesSection } from './GuaranteesSection';
import { PipelineDiagram } from './PipelineDiagram';
import { ProvidersStrip } from './ProvidersStrip';

function Section({
  id,
  eyebrow,
  title,
  description,
  children,
}: {
  id: string;
  eyebrow: string;
  title: string;
  description: string;
  children: ReactNode;
}) {
  return (
    <section aria-labelledby={`${id}-title`} className="scroll-mt-24">
      <header className="mb-8 max-w-2xl">
        <p className="font-mono text-2xs uppercase tracking-wider text-brand">{eyebrow}</p>
        <h2 id={`${id}-title`} className="mt-2 font-display text-[28px] font-medium leading-tight text-fg sm:text-[32px]">
          {title}
        </h2>
        <p className="mt-3 text-base text-fg-2">{description}</p>
      </header>
      {children}
    </section>
  );
}

/** Every section of the "How it works" page, below its header. */
export function AgentsView() {
  return (
    <div className="space-y-20 pb-8">
      <Section
        id="pipeline"
        eyebrow="The pipeline"
        title="Eight steps, in a fixed order"
        description="The plan never changes, so a trip takes the same road every time. Three searches run side by side to save time; everything after them waits its turn."
      >
        <PipelineDiagram />
      </Section>

      <Section
        id="providers"
        eyebrow="The partners"
        title="What each provider does"
        description="TripPilot does not invent prices or availability. Each fact comes from one of these services, and each one is cited in your plan."
      >
        <ProvidersStrip />
      </Section>

      <Section
        id="safety"
        eyebrow="Safety"
        title="Why a bad booking cannot happen"
        description="Booking is the only step that could spend money, so each rule is written as a refusal first. These are enforced by code and by the database, not by good intentions."
      >
        <GuaranteesSection />
      </Section>
    </div>
  );
}
