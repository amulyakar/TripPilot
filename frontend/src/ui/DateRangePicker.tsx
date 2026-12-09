import * as RP from '@radix-ui/react-popover';
import { CalendarDays, ChevronLeft, ChevronRight } from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { DayPicker, type DateRange } from 'react-day-picker';

import { cn } from '@/lib/cn';
import { formatDate, pluralize } from '@/lib/format';
import { useMediaQuery } from '@/lib/useMediaQuery';

import { controlSurface } from './Input';

export interface DateRangeValue {
  from?: string;
  to?: string;
}

export interface DateRangePickerProps {
  value: DateRangeValue;
  onChange: (value: DateRangeValue) => void;
  /** ISO `YYYY-MM-DD`. Earlier days are disabled. */
  minDate?: string;
  /** Longest stay in nights. Later return days are disabled and a longer pick restarts the range. */
  maxNights?: number;
  placeholder?: string;
  id?: string;
  disabled?: boolean;
  invalid?: boolean;
  className?: string;
  'aria-label'?: string;
  'aria-describedby'?: string;
  'aria-invalid'?: boolean;
}

const ISO = /^(\d{4})-(\d{2})-(\d{2})/;

/** ISO date to a local Date at midnight (no time zone shifting). */
function toDate(iso?: string): Date | undefined {
  const m = iso ? ISO.exec(iso) : null;
  return m ? new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3])) : undefined;
}

/** A local Date to ISO using local getters, never `toISOString` (which is UTC). */
function toISO(date: Date): string {
  const mm = String(date.getMonth() + 1).padStart(2, '0');
  const dd = String(date.getDate()).padStart(2, '0');
  return `${date.getFullYear()}-${mm}-${dd}`;
}

function nightsBetween(a: Date, b: Date): number {
  return Math.round((Date.UTC(b.getFullYear(), b.getMonth(), b.getDate()) - Date.UTC(a.getFullYear(), a.getMonth(), a.getDate())) / 86_400_000);
}

/** The visible summary: "20 Dec to 24 Dec, 4 nights". */
export function summariseRange(value: DateRangeValue): string | null {
  const from = toDate(value.from);
  const to = toDate(value.to);
  if (!from) return null;
  if (!to) return `${formatDate(value.from)} to …`;
  return `${formatDate(value.from)} to ${formatDate(value.to)}, ${pluralize(nightsBetween(from, to), 'night')}`;
}

/**
 * A date-range field: a button that opens a calendar in a popover.
 * Pick a departure, then a return; the popover closes when the range is complete.
 * Picking again starts a new range. Days before `minDate` and returns beyond
 * `maxNights` cannot be selected.
 */
export function DateRangePicker({
  value,
  onChange,
  minDate,
  maxNights,
  placeholder = 'Add dates',
  id,
  disabled,
  invalid,
  className,
  ...aria
}: DateRangePickerProps) {
  const [open, setOpen] = useState(false);
  const wide = useMediaQuery('(min-width: 768px)');
  const closeTimer = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => () => clearTimeout(closeTimer.current), []);

  const from = toDate(value.from);
  const to = toDate(value.to);
  const min = toDate(minDate);
  const selected: DateRange | undefined = from ? { from, to } : undefined;
  const summary = summariseRange(value);
  const isInvalid = invalid || aria['aria-invalid'];

  const month = from ?? min ?? new Date();
  const endMonth = useMemo(() => {
    const base = min ?? new Date();
    return new Date(base.getFullYear() + 1, base.getMonth() + 6, 1);
  }, [min]);

  function handleSelect(range: DateRange | undefined, trigger: Date) {
    if (!range?.from) {
      onChange({});
      return;
    }
    let next: DateRangeValue = { from: toISO(range.from), to: range.to ? toISO(range.to) : undefined };
    if (range.to && range.from.getTime() === range.to.getTime()) {
      // A same-day pick is the start of a trip, not a zero-night stay.
      next = { from: toISO(range.from) };
    } else if (range.to && maxNights && nightsBetween(range.from, range.to) > maxNights) {
      // Too long: treat the click as the start of a new range.
      next = { from: toISO(trigger) };
    }
    onChange(next);
    if (next.from && next.to) {
      clearTimeout(closeTimer.current);
      closeTimer.current = setTimeout(() => setOpen(false), 220);
    }
  }

  const disabledDays = useMemo(() => {
    const matchers: Array<{ before: Date } | { after: Date }> = [];
    if (min) matchers.push({ before: min });
    if (from && !to && maxNights) {
      matchers.push({ after: new Date(from.getFullYear(), from.getMonth(), from.getDate() + maxNights) });
    }
    return matchers;
  }, [min, from, to, maxNights]);

  const footer = !from
    ? 'Pick your departure day.'
    : !to
      ? 'Now pick your return day.'
      : `${pluralize(nightsBetween(from, to), 'night')} away.`;

  return (
    <RP.Root open={open} onOpenChange={setOpen}>
      <RP.Trigger asChild>
        <button
          type="button"
          id={id}
          disabled={disabled}
          aria-label={aria['aria-label'] ? `${aria['aria-label']}${summary ? `, ${summary}` : ''}` : undefined}
          // Inside a Field the name is the field's label plus the chosen dates (a bare label would hide the value).
          aria-labelledby={!aria['aria-label'] && id ? `${id}-label ${id}-value` : undefined}
          aria-describedby={aria['aria-describedby']}
          aria-invalid={isInvalid || undefined}
          className={cn(
            controlSurface,
            'group flex h-11 w-full items-center gap-2.5 px-3.5 text-left text-base outline-none md:text-sm',
            'data-[state=open]:border-brand data-[state=open]:ring-4 data-[state=open]:ring-brand/15',
            'disabled:pointer-events-none disabled:opacity-55',
            className,
          )}
        >
          <CalendarDays className="h-4 w-4 shrink-0 text-fg-3" aria-hidden />
          <span id={id ? `${id}-value` : undefined} className={cn('min-w-0 flex-1 truncate', summary ? 'tabular text-fg' : 'text-fg-3')}>
            {summary ?? placeholder}
          </span>
        </button>
      </RP.Trigger>
      <RP.Portal>
        <RP.Content
          align="start"
          sideOffset={8}
          collisionPadding={8}
          aria-label="Choose dates"
          className="tp-pop z-[70] max-w-[calc(100vw-1rem)] rounded-xl border border-line/20 bg-surface-2 p-4 text-fg shadow-pop outline-none"
        >
          <DayPicker
            mode="range"
            className="tp-cal"
            selected={selected}
            onSelect={handleSelect}
            resetOnSelect
            numberOfMonths={wide ? 2 : 1}
            defaultMonth={month}
            startMonth={min ? new Date(min.getFullYear(), min.getMonth(), 1) : undefined}
            endMonth={endMonth}
            disabled={disabledDays}
            weekStartsOn={1}
            showOutsideDays={false}
            animate={false}
            components={{
              Chevron: ({ orientation, className: c }) =>
                orientation === 'left' ? (
                  <ChevronLeft className={c} aria-hidden />
                ) : (
                  <ChevronRight className={c} aria-hidden />
                ),
            }}
          />
          <div className="mt-3 flex items-center justify-between gap-3 border-t border-line/15 pt-3">
            <p className="text-[13px] text-fg-3" aria-live="polite">
              {footer}
              {maxNights ? <span className="text-fg-3"> Up to {pluralize(maxNights, 'night')}.</span> : null}
            </p>
            {from ? (
              <button
                type="button"
                onClick={() => onChange({})}
                className="rounded-sm px-1 text-[13px] font-medium text-brand underline-offset-4 hover:underline"
              >
                Clear
              </button>
            ) : null}
          </div>
        </RP.Content>
      </RP.Portal>
    </RP.Root>
  );
}
