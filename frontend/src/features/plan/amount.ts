/**
 * Budget amounts as typed: whole numbers with thousands separators.
 *
 * The composer stores only the digits ("60000") and renders them grouped
 * ("60,000", or "6,00,000" for INR, which groups the Indian way). Re-grouping a
 * controlled input on every keystroke throws the caret to the end, so
 * `reformatWithCaret` also works out where the caret should land: the same
 * number of digits from the left as before the edit.
 */

/** Longest budget we accept: ten digits is already far beyond a holiday. */
const MAX_DIGITS = 10;

function locale(currency: string): string {
  return currency === 'INR' ? 'en-IN' : 'en-US';
}

/** Keep digits only, drop leading zeros, cap the length. */
export function sanitizeDigits(raw: string): string {
  const digits = raw.replace(/\D/g, '').replace(/^0+/, '');
  return digits.slice(0, MAX_DIGITS);
}

/** "60000" to "60,000" (or "60,000" for INR too; "600000" is "6,00,000" there). */
export function groupDigits(digits: string, currency: string): string {
  if (!digits) return '';
  return new Intl.NumberFormat(locale(currency)).format(Number(digits));
}

/** "INR 3,333": the currency code, then the grouped number. */
export function formatAmount(amount: number, currency: string): string {
  return `${currency} ${new Intl.NumberFormat(locale(currency), { maximumFractionDigits: 0 }).format(amount)}`;
}

export interface ReformattedAmount {
  /** Digits only, what the form stores. */
  digits: string;
  /** What the input shows. */
  text: string;
  /** Where the caret belongs in `text`. */
  caret: number;
}

/**
 * Re-group what was just typed and keep the caret beside the same digit.
 *
 * @param raw   the input's value after the edit
 * @param caret the input's `selectionStart` after the edit
 */
export function reformatWithCaret(raw: string, caret: number, currency: string): ReformattedAmount {
  const digits = sanitizeDigits(raw);
  const text = groupDigits(digits, currency);

  // Digits that sat left of the caret, ignoring zeros that sanitising removed
  // from the front (typing "0" into an empty field leaves nothing).
  const leftRaw = raw.slice(0, caret).replace(/\D/g, '');
  const leadingZerosDropped = raw.replace(/\D/g, '').length - raw.replace(/\D/g, '').replace(/^0+/, '').length;
  const digitsLeft = Math.max(0, Math.min(digits.length, leftRaw.length - leadingZerosDropped));

  let seen = 0;
  let position = 0;
  while (position < text.length && seen < digitsLeft) {
    if (/\d/.test(text[position])) seen += 1;
    position += 1;
  }
  return { digits, text, caret: position };
}
