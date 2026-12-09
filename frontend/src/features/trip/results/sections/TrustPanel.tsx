import { CircleAlert, CircleCheck, CircleHelp, CircleX, ShieldAlert, ShieldCheck } from 'lucide-react';

import { Badge, Button, Popover, PopoverContent, PopoverTrigger } from '@/ui';
import { cn } from '@/lib/cn';

import { CHECK_SPECS, type TrustView } from '../model/trust';
import { Disclosure } from '../parts/Disclosure';
import { Eyebrow, Panel } from '../parts/Panel';

interface TrustPanelProps {
  trust: TrustView;
  id?: string;
  className?: string;
}

function Stat({ value, label }: { value: string | number; label: string }) {
  return (
    <div className="rounded-lg bg-surface-2/60 px-3 py-2.5">
      <p className="tabular font-display text-2xl font-medium leading-none tracking-tight text-fg">{value}</p>
      <p className="mt-1.5 text-xs leading-4 text-fg-3">{label}</p>
    </div>
  );
}

/** What the seven checks are, in travel terms, for the popover. */
function HowChecked() {
  return (
    <Popover>
      <PopoverTrigger asChild>
        <Button variant="ghost" size="sm" leftIcon={CircleHelp} className="-ml-2 text-fg-2">
          How this was checked
        </Button>
      </PopoverTrigger>
      <PopoverContent className="max-h-[var(--radix-popover-content-available-height)] w-[min(24rem,calc(100vw-2rem))] overflow-y-auto p-5" align="start">
        <h3 className="font-display text-lg font-medium leading-tight text-fg">How this was checked</h3>
        <p className="mt-2 text-[13px] leading-5 text-fg-2">
          When the plan is finished, a program (not a person&apos;s judgement call) re-reads it before you see it. It runs
          seven checks on the flights, hotel, places, sums and bookings:
        </p>
        <ol className="mt-3 space-y-2.5">
          {CHECK_SPECS.map((spec, i) => (
            <li key={spec.key} className="flex gap-2.5 text-[13px] leading-5">
              <span className="tabular mt-px font-mono text-xs text-fg-3">{i + 1}</span>
              <span className="min-w-0">
                <span className="font-medium text-fg">{spec.pass}</span>
                <span className="block text-fg-3">{spec.how}</span>
              </span>
            </li>
          ))}
        </ol>
        <p className="mt-4 border-t border-line/10 pt-3 text-xs leading-5 text-fg-3">
          This shows that each fact traces back to a provider page or a sum. It cannot tell you whether a price is a good
          deal or a room is nice.
        </p>
      </PopoverContent>
    </Popover>
  );
}

export function TrustPanel({ trust, id, className }: TrustPanelProps) {
  const total = trust.checks.length;
  // Notes start closed when everything passed; when checks failed (or never ran) they are the explanation.
  const warningsOpen = trust.warningCount > 0 && !trust.allPassed;

  const aside = !trust.available ? (
    <Badge tone="warning" icon={ShieldAlert}>
      Not checked
    </Badge>
  ) : trust.allPassed ? (
    <Badge tone="success" icon={CircleCheck} data-testid="trust-summary-badge">
      {trust.passedCount} of {total} passed
    </Badge>
  ) : (
    <Badge tone="warning" icon={CircleAlert} data-testid="trust-summary-badge">
      {trust.passedCount} of {total} passed
    </Badge>
  );

  return (
    <Panel id={id} icon={trust.available ? ShieldCheck : ShieldAlert} eyebrow="Checked by code" title="Verified by code" className={className} aside={aside}>
      {trust.available ? (
        <>
          <div className="grid grid-cols-3 gap-2.5" data-testid="trust-stats">
            <Stat value={`${trust.passedCount}/${total}`} label="checks passed" />
            <Stat value={trust.claimCount} label="figures checked" />
            <Stat value={trust.sourceCount} label="sources cited" />
          </div>

          <ul className="mt-5 space-y-1" aria-label="The checks" data-testid="trust-checks">
            {trust.checks.map((check) => (
              <li key={check.key} className="flex items-start gap-3 py-1.5" data-passed={check.passed}>
                {check.passed ? (
                  <CircleCheck className="mt-0.5 h-[18px] w-[18px] shrink-0 text-teal" aria-hidden />
                ) : (
                  <CircleX className="mt-0.5 h-[18px] w-[18px] shrink-0 text-danger" aria-hidden />
                )}
                <span className={cn('text-sm leading-6', check.passed ? 'text-fg-2' : 'font-medium text-fg')}>
                  <span className="sr-only">{check.passed ? 'Passed: ' : 'Failed: '}</span>
                  {check.label}
                </span>
              </li>
            ))}
          </ul>
        </>
      ) : (
        <p
          data-testid="trust-unavailable"
          className="rounded-lg border border-dashed border-line/25 bg-surface-2/40 p-5 text-sm leading-6 text-fg-2"
        >
          The checks did not run for this trip, so none of its figures have been verified.
        </p>
      )}

      {trust.review ? (
        <figure className="mt-5 rounded-lg border-l-2 border-teal/60 bg-surface-2/50 py-3 pl-4 pr-3">
          <Eyebrow>The review</Eyebrow>
          <blockquote data-testid="trust-review" className="mt-1.5 text-sm leading-6 text-fg-2">
            {trust.review}
          </blockquote>
        </figure>
      ) : null}

      {trust.unverifiedClaims.length ? (
        <div className="mt-5" data-testid="trust-unverified">
          <Eyebrow className="mb-2 text-warning">Not traced to a source ({trust.unverifiedClaims.length})</Eyebrow>
          <ul className="space-y-1.5">
            {trust.unverifiedClaims.map((claim) => (
              <li key={claim.text} className="flex items-start gap-2.5 text-[13px] leading-5 text-fg-2">
                <CircleAlert className="mt-0.5 h-3.5 w-3.5 shrink-0 text-warning" aria-hidden />
                <span className="min-w-0 break-words">{claim.text}</span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {trust.warningGroups.length ? (
        <Disclosure
          key={trust.warningCount}
          label="Notes from this run"
          count={trust.warningCount}
          defaultOpen={warningsOpen}
          className="mt-4 border-t border-line/10 pt-1"
        >
          <div className="space-y-4 pb-2 pt-1" data-testid="trust-warnings">
            {trust.warningGroups.map((group) => (
              <div key={group.title}>
                <Eyebrow className="mb-1.5">{group.title}</Eyebrow>
                <ul className="space-y-1.5">
                  {group.items.map((item) => (
                    <li key={item} className="flex items-start gap-2.5 text-[13px] leading-5 text-fg-2">
                      <span aria-hidden className="mt-2 h-1 w-1 shrink-0 rounded-full bg-fg-3" />
                      <span className="min-w-0 break-words">{item}</span>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        </Disclosure>
      ) : null}

      <div className="mt-3 border-t border-line/10 pt-2">
        <HowChecked />
      </div>
    </Panel>
  );
}
