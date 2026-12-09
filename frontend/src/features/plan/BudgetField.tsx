import { useLayoutEffect, useRef } from 'react';

import { Input, Select } from '@/ui';

import { groupDigits, reformatWithCaret } from './amount';
import { CURRENCIES, type Currency } from './tripForm';

interface BudgetFieldProps {
  id?: string;
  currency: Currency;
  /** Digits only. */
  amount: string;
  onCurrencyChange: (currency: Currency) => void;
  onAmountChange: (digits: string) => void;
  onBlur?: () => void;
  disabled?: boolean;
  /** Injected by `Field`. */
  'aria-describedby'?: string;
  'aria-invalid'?: boolean;
}

const CURRENCY_OPTIONS = CURRENCIES.map((code) => ({ value: code, label: code }));

/** A currency select beside an amount that groups its thousands as you type. */
export function BudgetField({
  id,
  currency,
  amount,
  onCurrencyChange,
  onAmountChange,
  onBlur,
  disabled,
  'aria-describedby': describedBy,
  'aria-invalid': invalid,
}: BudgetFieldProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const caret = useRef<number | null>(null);

  // Re-grouping changes the text under the caret; put it back beside the same digit.
  useLayoutEffect(() => {
    const input = inputRef.current;
    if (caret.current !== null && input && document.activeElement === input) {
      input.setSelectionRange(caret.current, caret.current);
    }
    caret.current = null;
  });

  return (
    <div className="flex gap-2">
      <Select
        aria-label="Currency"
        value={currency}
        onValueChange={(value) => onCurrencyChange(value as Currency)}
        options={CURRENCY_OPTIONS}
        className="w-[6.25rem] shrink-0"
        disabled={disabled}
      />
      <Input
        id={id}
        ref={inputRef}
        value={groupDigits(amount, currency)}
        inputMode="numeric"
        autoComplete="off"
        placeholder="60,000"
        invalid={invalid}
        aria-describedby={describedBy}
        disabled={disabled}
        wrapperClassName="tabular min-w-0 flex-1"
        onBlur={onBlur}
        onChange={(event) => {
          const next = reformatWithCaret(
            event.target.value,
            event.target.selectionStart ?? event.target.value.length,
            currency,
          );
          caret.current = next.caret;
          onAmountChange(next.digits);
        }}
      />
    </div>
  );
}
