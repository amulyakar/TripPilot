import { ChevronDown, Users } from 'lucide-react';

import { cn } from '@/lib/cn';
import { pluralize } from '@/lib/format';
import { NumberStepper, Popover, PopoverContent, PopoverTrigger } from '@/ui';
import { controlSurface } from '@/ui/Input';

import { MAX_TRAVELLERS, MIN_TRAVELLERS } from './tripForm';

interface TravellersFieldProps {
  id?: string;
  value: number;
  onValueChange: (value: number) => void;
  onClose?: () => void;
  disabled?: boolean;
  /** Injected by `Field`. */
  'aria-describedby'?: string;
  'aria-invalid'?: boolean;
}

/** The travellers control: a button that reads "2 travellers" and opens a stepper. */
export function TravellersField({
  id,
  value,
  onValueChange,
  onClose,
  disabled,
  'aria-describedby': describedBy,
  'aria-invalid': invalid,
}: TravellersFieldProps) {
  return (
    <Popover onOpenChange={(open) => !open && onClose?.()}>
      <PopoverTrigger asChild>
        <button
          id={id}
          type="button"
          disabled={disabled}
          aria-describedby={describedBy}
          aria-invalid={invalid || undefined}
          className={cn(
            controlSurface,
            'group flex h-11 w-full items-center gap-2.5 px-3.5 text-left text-base md:text-sm',
            'data-[state=open]:border-brand/70 data-[state=open]:ring-4 data-[state=open]:ring-brand/15',
            'disabled:pointer-events-none disabled:opacity-55',
          )}
        >
          <Users aria-hidden className="h-4 w-4 shrink-0 text-fg-3" />
          <span className="flex-1 truncate tabular">{pluralize(value, 'traveller')}</span>
          <ChevronDown
            aria-hidden
            className="h-4 w-4 shrink-0 text-fg-3 transition-transform duration-200 group-data-[state=open]:rotate-180"
          />
        </button>
      </PopoverTrigger>
      <PopoverContent align="start" className="w-72">
        <div className="space-y-3">
          <NumberStepper
            label="Travellers"
            showLabel
            unit={value === 1 ? 'person' : 'people'}
            value={value}
            onValueChange={onValueChange}
            min={MIN_TRAVELLERS}
            max={MAX_TRAVELLERS}
          />
          <p className="text-[13px] leading-relaxed text-fg-3">
            Up to {MAX_TRAVELLERS} on one trip. Everyone flies the same flights and shares the hotel plan.
          </p>
        </div>
      </PopoverContent>
    </Popover>
  );
}
