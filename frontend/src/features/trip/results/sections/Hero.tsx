import { CalendarDays, Check, CircleCheck, CircleX, Copy, Download, Info, RotateCw, TriangleAlert, Users, Wallet } from 'lucide-react';
import { useState } from 'react';

import { Button, DestinationArt, toast } from '@/ui';
import { cn } from '@/lib/cn';
import { formatDateRange, pluralize } from '@/lib/format';
import { STYLE_INFO } from '@/lib/travelStyles';

import { downloadReportPdf, reportFilename } from '../model/download';
import { buildSummaryText } from '../model/summary';
import type { StatusTone, TripView } from '../model/tripView';
import { money } from '../parts/money';
import { useCopy } from '../parts/useCopy';

interface HeroProps {
  view: TripView;
  onRerun?: () => void;
  rerunning?: boolean;
}

const TONE_ICON: Record<StatusTone, { icon: typeof Info; className: string }> = {
  teal: { icon: CircleCheck, className: 'text-[#5eead4]' },
  warning: { icon: TriangleAlert, className: 'text-[#fcd34d]' },
  danger: { icon: CircleX, className: 'text-[#fda4af]' },
  neutral: { icon: Info, className: 'text-white/80' },
};

/** Buttons that sit on the art: legible on every palette in both themes. */
const ON_ART =
  'border border-white/30 bg-white/10 text-white backdrop-blur-sm hover:border-white/50 hover:bg-white/20 hover:text-white';

const FACT =
  'inline-flex items-center gap-2 rounded-full bg-black/30 px-3.5 py-1.5 text-sm text-white ring-1 ring-white/15 backdrop-blur-sm';

function titleCase(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export function Hero({ view, onRerun, rerunning }: HeroProps) {
  const { header, status, budget } = view;
  const [downloading, setDownloading] = useState(false);
  const { copied, copy } = useCopy();
  const tone = TONE_ICON[status.tone];
  const StatusIcon = tone.icon;

  const onDownload = async () => {
    setDownloading(true);
    try {
      await downloadReportPdf(view.workflowId, reportFilename(header.title, header.departDate));
      toast.success('Report downloaded');
    } catch (error) {
      toast.error(error instanceof Error ? error.message : 'The report could not be downloaded.');
    } finally {
      setDownloading(false);
    }
  };

  const onCopy = async () => {
    const ok = await copy(buildSummaryText(view));
    if (ok) toast.success('Summary copied');
    else toast.error('Could not copy. Select the text and copy it yourself.');
  };

  const dates =
    header.departDate && header.returnDate ? formatDateRange(header.departDate, header.returnDate, { compact: true, year: true }) : null;
  const interests = header.interests.map(titleCase);
  const style = STYLE_INFO[header.style];
  const StyleIcon = style.icon;

  return (
    <header data-testid="trip-hero">
      <DestinationArt
        city={header.destination || header.title}
        interests={header.interests}
        className="rounded-xl shadow-pop ring-1 ring-white/10"
      >
        <div className="flex min-h-[340px] flex-col justify-between gap-8 p-6 sm:min-h-[380px] sm:p-8 lg:p-10">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p
              data-testid="trip-status"
              className="inline-flex items-center gap-2 rounded-full bg-black/35 py-1.5 pl-2.5 pr-4 text-[13px] font-medium text-white ring-1 ring-white/20 backdrop-blur-md"
            >
              <StatusIcon className={cn('h-4 w-4 shrink-0', tone.className)} aria-hidden />
              {status.line}
            </p>
            {view.warnings.length ? (
              <a
                href="#verified"
                className="rounded-full px-2 py-1 text-[13px] text-white/85 underline underline-offset-4 hover:text-white"
              >
                {pluralize(view.warnings.length, 'note')} on this plan
              </a>
            ) : null}
          </div>

          <div className="min-w-0">
            <p className="mb-3 font-mono text-xs uppercase tracking-[0.2em] text-white/75">
              {header.originCode && header.destinationCode
                ? `${header.originCode} → ${header.destinationCode}`
                : 'Your itinerary'}
            </p>
            <h1 className="font-display text-[40px] font-medium leading-[1.04] tracking-tight text-white [overflow-wrap:anywhere] sm:text-6xl lg:text-7xl">
              {header.origin && header.destination ? (
                <>
                  {header.origin} <span className="font-normal italic text-white/60">to</span> {header.destination}
                </>
              ) : (
                header.title
              )}
            </h1>

            <ul className="mt-5 flex flex-wrap gap-2.5" aria-label="Trip details">
              {dates ? (
                <li className={FACT}>
                  <CalendarDays className="h-4 w-4 shrink-0 text-white/75" aria-hidden />
                  <span>
                    {dates}
                    {header.nights !== null ? <span className="text-white/70"> · {pluralize(header.nights, 'night')}</span> : null}
                  </span>
                </li>
              ) : null}
              <li className={FACT}>
                <Users className="h-4 w-4 shrink-0 text-white/75" aria-hidden />
                {pluralize(header.travellers, 'traveller')}
              </li>
              {header.budget ? (
                <li className={FACT}>
                  <Wallet className="h-4 w-4 shrink-0 text-white/75" aria-hidden />
                  Budget {money(header.budget, header.currency)}
                </li>
              ) : null}
              <li className={FACT} data-testid="trip-style">
                <StyleIcon className="h-4 w-4 shrink-0 text-white/75" aria-hidden />
                <span>
                  <span className="sr-only">Travel style: </span>
                  {style.label}
                </span>
              </li>
              {interests.length ? <li className="px-1 py-1.5 text-sm text-white/80">{interests.join(' · ')}</li> : null}
            </ul>
          </div>

          <div className="flex flex-wrap items-end justify-between gap-x-8 gap-y-5">
            <div className="flex flex-wrap items-center gap-2.5">
              <Button
                // One primary action per view: while the plan waits to be booked, that is "Book this trip".
                variant={view.review ? 'ghost' : 'primary'}
                className={view.review ? ON_ART : undefined}
                leftIcon={Download}
                loading={downloading}
                onClick={onDownload}
                data-testid="download-pdf"
              >
                Download PDF
              </Button>
              {onRerun && !view.review ? (
                // While the plan waits for a go-ahead, the review bar carries "Regenerate itinerary".
                <Button variant="ghost" className={ON_ART} leftIcon={RotateCw} loading={rerunning} onClick={onRerun}>
                  Plan again
                </Button>
              ) : null}
              <Button variant="ghost" className={ON_ART} leftIcon={copied ? Check : Copy} onClick={onCopy}>
                {copied ? 'Copied' : 'Copy summary'}
              </Button>
            </div>

            {budget ? (
              <div className="text-left sm:text-right" data-testid="hero-total">
                <p className="font-mono text-2xs uppercase tracking-[0.16em] text-white/75">Flights and hotel</p>
                <p className="tabular font-display text-[40px] font-medium leading-none tracking-tight text-white sm:text-5xl">
                  {money(budget.spent, budget.currency)}
                </p>
                <p className={cn('mt-1.5 text-sm', budget.over ? 'font-medium text-[#fda4af]' : 'text-white/80')}>
                  {budget.over
                    ? `${money(budget.overBy, budget.currency)} over your ${money(budget.total, budget.currency)} budget`
                    : `of your ${money(budget.total, budget.currency)} budget`}
                </p>
              </div>
            ) : null}
          </div>
        </div>
      </DestinationArt>
    </header>
  );
}
