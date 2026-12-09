import { MapPin } from 'lucide-react';
import { useId, useState, type KeyboardEvent, type ReactNode } from 'react';

import { cn } from '@/lib/cn';
import { Input } from '@/ui';

import type { CityOption } from './cities';
import { useCityOptions } from './destinations';

interface CityComboboxProps {
  id?: string;
  value: string;
  onValueChange: (value: string) => void;
  onBlur?: () => void;
  placeholder?: string;
  /** The city at the other end of the trip; it is not suggested again. */
  exclude?: string;
  disabled?: boolean;
  leftIcon?: ReactNode;
  'aria-label'?: string;
  /** Injected by `Field`, which wires the error message to the input. */
  'aria-describedby'?: string;
  'aria-invalid'?: boolean;
}

/** Wrap the part of `text` that matches `query`, so the eye finds why it was suggested. */
function Matched({ text, query }: { text: string; query: string }) {
  const q = query.trim().toLowerCase();
  const at = q ? text.toLowerCase().indexOf(q) : -1;
  if (at < 0) return <>{text}</>;
  return (
    <>
      {text.slice(0, at)}
      <span className="text-brand">{text.slice(at, at + q.length)}</span>
      {text.slice(at + q.length)}
    </>
  );
}

/**
 * A text field with city suggestions (the ARIA 1.2 combobox pattern).
 *
 * Typing is always free: a suggestion is a shortcut, not a requirement. Arrow
 * keys move through the list, Enter picks the highlighted city (and, with
 * nothing highlighted, submits the form as usual), Escape closes the list.
 *
 * The highlighted row is remembered by city, not by position, so a fresher
 * list arriving from the server never moves the highlight under your finger.
 */
export function CityCombobox({
  id,
  value,
  onValueChange,
  onBlur,
  placeholder,
  exclude,
  disabled,
  leftIcon,
  'aria-label': ariaLabel,
  'aria-describedby': describedBy,
  'aria-invalid': invalid,
}: CityComboboxProps) {
  const listId = useId();
  const [open, setOpen] = useState(false);
  const [activeCity, setActiveCity] = useState<string | null>(null);

  const options = useCityOptions(value, exclude ?? '', open);

  // A list that would only repeat what is already in the box is just noise.
  const onlyEcho =
    options.length === 1 && options[0].city.toLowerCase() === value.trim().toLowerCase();
  const visible = open && options.length > 0 && !onlyEcho;

  const active = activeCity === null ? -1 : options.findIndex((option) => option.city === activeCity);
  const optionId = (index: number) => `${listId}-option-${index}`;

  function close() {
    setOpen(false);
    setActiveCity(null);
  }

  function choose(option: CityOption) {
    onValueChange(option.city);
    close();
  }

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    switch (event.key) {
      case 'ArrowDown': {
        if (!options.length) return;
        event.preventDefault();
        if (!visible) {
          setOpen(true);
          setActiveCity(options[0].city);
        } else {
          setActiveCity(options[(active + 1) % options.length].city);
        }
        break;
      }
      case 'ArrowUp': {
        if (!options.length) return;
        event.preventDefault();
        if (!visible) {
          setOpen(true);
          setActiveCity(options[options.length - 1].city);
        } else {
          setActiveCity(options[active <= 0 ? options.length - 1 : active - 1].city);
        }
        break;
      }
      case 'Enter': {
        if (visible && active >= 0) {
          // Picking a city must not also submit the form.
          event.preventDefault();
          choose(options[active]);
        }
        break;
      }
      case 'Escape': {
        if (visible) {
          // Close the list, not whatever sits around it.
          event.preventDefault();
          event.stopPropagation();
          close();
        }
        break;
      }
      case 'Tab': {
        close();
        break;
      }
      default:
    }
  }

  return (
    <div className="relative">
      <Input
        id={id}
        value={value}
        placeholder={placeholder}
        disabled={disabled}
        invalid={invalid}
        leftIcon={leftIcon}
        role="combobox"
        aria-label={ariaLabel}
        aria-describedby={describedBy}
        aria-expanded={visible}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={visible && active >= 0 ? optionId(active) : undefined}
        autoComplete="off"
        autoCapitalize="words"
        spellCheck={false}
        maxLength={80}
        onChange={(event) => {
          onValueChange(event.target.value);
          setOpen(true);
          setActiveCity(null);
        }}
        // Opened by a click, typing or the arrow keys, but not by bare focus: after a failed
        // submit the form focuses the first gap, and a list springing open would cover the rest.
        onClick={() => setOpen(true)}
        onBlur={() => {
          close();
          onBlur?.();
        }}
        onKeyDown={onKeyDown}
      />

      {visible && (
        <ul
          id={listId}
          role="listbox"
          aria-label="Suggested cities"
          className={cn(
            'absolute left-0 right-0 top-full z-40 mt-1.5 max-h-80 overflow-auto rounded-lg border border-line/20 sm:min-w-[19rem]',
            'bg-surface-2 p-1.5 shadow-pop animate-fade-up',
          )}
        >
          {options.map((option, index) => (
            <li
              key={option.city}
              id={optionId(index)}
              role="option"
              aria-selected={index === active}
              // Keep focus in the input so a click can't blur (and close) the list first.
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => choose(option)}
              onMouseMove={() => activeCity !== option.city && setActiveCity(option.city)}
              className={cn(
                'flex cursor-pointer items-center gap-3 rounded-md px-2.5 py-2 transition-colors duration-150',
                index === active ? 'bg-surface-3' : 'hover:bg-surface-3/60',
              )}
            >
              <span
                aria-hidden
                className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-brand/15 text-brand"
              >
                <MapPin className="h-4 w-4" />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm font-medium text-fg">
                  <Matched text={option.city} query={value} />
                </span>
                <span className="block truncate text-[13px] text-fg-3">
                  {option.country}
                  {option.note ? ` · ${option.note}` : ''}
                </span>
              </span>
              {option.iata && (
                <span aria-hidden className="shrink-0 font-mono text-2xs uppercase tracking-wider text-fg-3">
                  {option.iata}
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
