import { ArrowLeftRight, ArrowRight, CircleAlert, LayoutGrid, PenLine, PlaneLanding, PlaneTakeoff, Sparkles } from 'lucide-react';
import { motion, useReducedMotion } from 'motion/react';
import { useState, type ReactNode, type Ref } from 'react';

import { todayISO } from '@/api/travel';
import { cn } from '@/lib/cn';
import { Button, Card, Chip, DateRangePicker, Field, Textarea } from '@/ui';

import { BudgetField } from './BudgetField';
import { CityCombobox } from './CityCombobox';
import { INTEREST_ICONS } from './interests';
import { TravellersField } from './TravellersField';
import { TravelStyleField } from './TravelStyleField';
import { INTEREST_LABELS, MAX_NIGHTS, MAX_REQUEST_CHARS } from './tripForm';
import type { PlanComposer } from './usePlanComposer';

interface ComposerProps {
  composer: PlanComposer;
  formRef: Ref<HTMLFormElement>;
  className?: string;
}

/** The label above a group of controls, set like a `Field` label. */
function Caption({ children, aside }: { children: ReactNode; aside?: ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <p className="text-[13px] font-medium leading-5 text-fg-2">{children}</p>
      {aside && <p className="font-mono text-2xs uppercase tracking-[0.14em] text-fg-3">{aside}</p>}
    </div>
  );
}

/** The counter under the textarea; it warms up near the limit and never blocks typing. */
function CharCounter({ count }: { count: number }) {
  const over = count > MAX_REQUEST_CHARS;
  const near = count > MAX_REQUEST_CHARS * 0.9;
  return (
    <span
      aria-live="polite"
      className={cn(
        'font-mono text-2xs tabular tracking-wide',
        over ? 'text-danger' : near ? 'text-warning' : 'text-fg-3',
      )}
    >
      {count.toLocaleString('en-US')} / {MAX_REQUEST_CHARS.toLocaleString('en-US')}
    </span>
  );
}

export function Composer({ composer, formRef, className }: ComposerProps) {
  const reduced = useReducedMotion();
  const [swapTurns, setSwapTurns] = useState(0);
  const { draft, errors, pending, mode } = composer;
  const today = todayISO();

  const inText = mode === 'text';

  return (
    <form
      id="composer"
      ref={formRef}
      noValidate
      aria-label="Plan a trip"
      onSubmit={composer.submit}
      className={cn('relative scroll-mt-24', className)}
    >
      <Card variant="glass" className="relative p-4 shadow-pop sm:p-6">
        {/* Pending: a quiet line sweeps along the top edge of the card. */}
        {pending && (
          <span aria-hidden className="absolute inset-x-6 top-0 h-0.5 overflow-hidden rounded-full">
            {reduced ? (
              <span className="block h-full w-full bg-brand/60" />
            ) : (
              <motion.span
                className="block h-full w-1/3 rounded-full bg-brand-gradient"
                initial={{ x: '-100%' }}
                animate={{ x: '300%' }}
                transition={{ duration: 1.3, ease: 'easeInOut', repeat: Infinity }}
              />
            )}
          </span>
        )}

        {/* A prefill lands with a brief ring so the change is noticed, not just scrolled to. */}
        {composer.prefillCount > 0 && !reduced && (
          <motion.span
            key={composer.prefillCount}
            aria-hidden
            className="pointer-events-none absolute -inset-px rounded-[inherit] ring-2 ring-brand/70"
            initial={{ opacity: 1 }}
            animate={{ opacity: 0 }}
            transition={{ duration: 1.2, ease: 'easeOut' }}
          />
        )}

        <fieldset
          disabled={pending}
          className="min-w-0 space-y-5 border-0 p-0 transition-opacity duration-300 disabled:opacity-60"
        >
          <legend className="sr-only">Trip details</legend>

          {inText ? (
            <div className="space-y-3 animate-fade-up" data-plan-field="text">
              <Field label="Describe your trip" htmlFor="plan-text" error={composer.textError}>
                <Textarea
                  id="plan-text"
                  value={composer.text}
                  rows={6}
                  placeholder={
                    'A long weekend in Jaipur from Mumbai, two of us, around 40,000 rupees. ' +
                    'We love old forts and good food. Leaving on 12 December, back on the 15th.'
                  }
                  onChange={(event) => composer.setText(event.target.value)}
                  onBlur={() => composer.touch('text')}
                  className="min-h-[9.5rem] resize-y text-base"
                />
              </Field>
              <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-2">
                <p className="max-w-xl text-[13px] leading-relaxed text-fg-3">
                  TripPilot reads this the way it reads the form. It needs where you are going, your dates,
                  how many of you and a budget. If something essential is missing, the run stops and says
                  what. Bookings are tests: no money moves.
                </p>
                <CharCounter count={composer.text.length} />
              </div>
            </div>
          ) : (
            <div className="space-y-5 animate-fade-up">
              {/* Row one: the route and the dates, reading like a search bar on desktop. */}
              {/* `grid-cols-1` is `minmax(0, 1fr)`: without it an input's own width can stretch the column past the card. */}
              <div className="grid grid-cols-1 gap-3 md:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] md:gap-x-2 lg:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)_minmax(0,1.3fr)]">
                <div data-plan-field="origin">
                  <Field label="From" htmlFor="plan-from" error={errors.origin}>
                    <CityCombobox
                      id="plan-from"
                      value={draft.origin}
                      exclude={draft.destination}
                      onValueChange={(origin) => composer.patch({ origin })}
                      onBlur={() => composer.touch('origin')}
                      placeholder="Delhi"
                      leftIcon={<PlaneTakeoff aria-hidden className="h-4 w-4" />}
                    />
                  </Field>
                </div>

                {/* On a phone this row has no height: the button straddles the gap between the two cities. */}
                <div className="relative z-10 flex h-0 items-center justify-end pr-3 md:h-auto md:items-start md:justify-center md:pr-0 md:pt-[1.875rem]">
                  {/* The cities stack on a phone, so the arrows turn to point up and down. */}
                  <span className="rotate-90 md:rotate-0">
                    <motion.button
                      type="button"
                      aria-label="Swap origin and destination"
                      onClick={() => {
                        composer.swapCities();
                        setSwapTurns((turns) => turns + 1);
                      }}
                      animate={{ rotate: reduced ? 0 : swapTurns * 180 }}
                      transition={{ type: 'spring', stiffness: 320, damping: 22 }}
                      whileTap={reduced ? undefined : { scale: 0.9 }}
                      className={cn(
                        'grid h-11 w-11 place-items-center rounded-full border border-line/20 bg-surface text-fg-2 shadow-card',
                        'transition-colors duration-200 hover:border-brand/50 hover:text-brand md:h-9 md:w-9',
                      )}
                    >
                      <ArrowLeftRight aria-hidden className="h-4 w-4" />
                    </motion.button>
                  </span>
                </div>

                <div data-plan-field="destination">
                  <Field label="To" htmlFor="plan-to" error={errors.destination}>
                    <CityCombobox
                      id="plan-to"
                      value={draft.destination}
                      exclude={draft.origin}
                      onValueChange={(destination) => composer.patch({ destination })}
                      onBlur={() => composer.touch('destination')}
                      placeholder="Goa"
                      leftIcon={<PlaneLanding aria-hidden className="h-4 w-4" />}
                    />
                  </Field>
                </div>

                <div data-plan-field="dates" className="md:col-span-3 lg:col-span-1">
                  <Field
                    label="Dates"
                    htmlFor="plan-dates"
                    error={errors.dates}
                    hint={`Up to ${MAX_NIGHTS} nights`}
                  >
                    <DateRangePicker
                      value={draft.dates}
                      minDate={today}
                      maxNights={MAX_NIGHTS}
                      placeholder="Add dates"
                      onChange={(dates) => {
                        composer.patch({ dates });
                        if (dates.from && dates.to) composer.touch('dates');
                      }}
                    />
                  </Field>
                </div>
              </div>

              {/* Row two: who is going and what they can spend. */}
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-[13rem_minmax(0,1fr)] lg:grid-cols-[minmax(0,1fr)_minmax(0,2fr)] lg:gap-2">
                <div data-plan-field="travellers">
                  <Field label="Travellers" htmlFor="plan-travellers" error={errors.travellers}>
                    <TravellersField
                      id="plan-travellers"
                      value={draft.travellers}
                      onValueChange={(travellers) => composer.patch({ travellers })}
                      onClose={() => composer.touch('travellers')}
                    />
                  </Field>
                </div>

                <div data-plan-field="budget">
                  <Field
                    label="Total budget"
                    htmlFor="plan-budget"
                    error={errors.budget}
                    hint={composer.hint ? composer.hint.text : 'For everyone, flights and hotel included'}
                  >
                    <BudgetField
                      id="plan-budget"
                      currency={draft.currency}
                      amount={draft.budget}
                      onCurrencyChange={(currency) => composer.patch({ currency })}
                      onAmountChange={(budget) => composer.patch({ budget })}
                      onBlur={() => composer.touch('budget')}
                    />
                  </Field>
                </div>
              </div>

              {/* How the flight and hotel get picked, right after the budget they are picked within. */}
              <TravelStyleField value={draft.style} onValueChange={(style) => composer.patch({ style })} />

              {/* Interests */}
              <div className="space-y-2.5">
                <Caption aside="Optional">What are you into?</Caption>
                <div role="group" aria-label="Interests" className="flex flex-wrap gap-2">
                  {INTEREST_LABELS.map((label) => {
                    const Icon = INTEREST_ICONS[label];
                    return (
                      <Chip
                        key={label}
                        selected={draft.interests.includes(label)}
                        onSelectedChange={(on) => composer.setInterest(label, on)}
                        icon={<Icon aria-hidden className="h-4 w-4" />}
                      >
                        {label}
                      </Chip>
                    );
                  })}
                </div>
              </div>
            </div>
          )}

          {composer.submitError && (
            <div
              role="alert"
              className="flex items-start gap-3 rounded-md border border-danger/30 bg-danger/10 p-3.5 animate-fade-up"
            >
              <CircleAlert aria-hidden className="mt-0.5 h-4 w-4 shrink-0 text-danger" />
              <div className="min-w-0 space-y-0.5">
                <p className="text-sm font-medium text-fg">We could not start this trip</p>
                <p className="text-sm leading-relaxed text-fg-2">{composer.submitError}</p>
              </div>
            </div>
          )}
        </fieldset>

        {/* Actions */}
        <div className="mt-6 flex flex-col-reverse gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex flex-wrap items-center gap-x-1 gap-y-1 sm:-ml-2">
            <Button
              type="button"
              variant="ghost"
              size="sm"
              disabled={pending}
              onClick={() => composer.setMode(inText ? 'form' : 'text')}
              leftIcon={inText ? <LayoutGrid aria-hidden className="h-4 w-4" /> : <PenLine aria-hidden className="h-4 w-4" />}
            >
              {inText ? 'Use the trip form' : 'Describe it in your own words'}
            </Button>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              className="text-brand hover:text-brand"
              disabled={pending}
              onClick={composer.tryDelhiToGoa}
              leftIcon={<Sparkles aria-hidden className="h-4 w-4" />}
            >
              Try Delhi to Goa
            </Button>
          </div>

          <Button
            type="submit"
            variant="primary"
            size="lg"
            loading={pending}
            rightIcon={pending ? undefined : <ArrowRight aria-hidden className="h-4 w-4" />}
            className="w-full sm:w-auto sm:min-w-[11rem]"
          >
            {pending ? 'Starting your trip' : 'Plan my trip'}
          </Button>
        </div>
      </Card>
    </form>
  );
}
