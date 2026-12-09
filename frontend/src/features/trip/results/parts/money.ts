import { formatMoney } from '@/lib/format';

/**
 * Money as shown on this page. Rupee amounts are rounded to whole rupees (a
 * 4-night rate of 7,164.83 reads as ₹7,165) so the big numbers stay calm and
 * still add up; every other currency keeps its cents, because a sandbox fare of
 * EUR 267.42 loses meaning when rounded.
 */
export function money(amount: number | null | undefined, currency: string): string {
  return formatMoney(amount, currency, { decimals: (currency || '').toUpperCase() === 'INR' ? 0 : undefined });
}
