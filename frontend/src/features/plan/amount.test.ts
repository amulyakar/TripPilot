import { describe, expect, it } from 'vitest';

import { formatAmount, groupDigits, reformatWithCaret, sanitizeDigits } from './amount';

describe('sanitizeDigits', () => {
  it('keeps digits only, drops leading zeros and caps the length', () => {
    expect(sanitizeDigits('1,23,456')).toBe('123456');
    expect(sanitizeDigits('abc')).toBe('');
    expect(sanitizeDigits('0')).toBe('');
    expect(sanitizeDigits('007')).toBe('7');
    expect(sanitizeDigits('123456789012345')).toHaveLength(10);
  });
});

describe('groupDigits', () => {
  it('groups the Indian way for INR and the western way otherwise', () => {
    expect(groupDigits('60000', 'INR')).toBe('60,000');
    expect(groupDigits('600000', 'INR')).toBe('6,00,000');
    expect(groupDigits('600000', 'USD')).toBe('600,000');
    expect(groupDigits('', 'INR')).toBe('');
  });
});

describe('formatAmount', () => {
  it('writes the currency code then the grouped, rounded number', () => {
    expect(formatAmount(3333, 'INR')).toBe('INR 3,333');
    expect(formatAmount(1234567, 'USD')).toBe('USD 1,234,567');
    expect(formatAmount(1234.6, 'EUR')).toBe('EUR 1,235');
  });
});

describe('reformatWithCaret', () => {
  it('keeps the caret beside the digit that was just typed', () => {
    // "6,000" with a 0 typed at the very end: caret was 6, value "6,0000".
    const end = reformatWithCaret('6,0000', 6, 'USD');
    expect(end.text).toBe('60,000');
    expect(end.caret).toBe(6);
  });

  it('moves the caret across a freshly inserted separator', () => {
    // "999" then a 9 typed after the first digit: "9,999" shows as "9,999"; caret after two digits.
    const mid = reformatWithCaret('99,99', 2, 'USD');
    expect(mid.text).toBe('9,999');
    expect(mid.caret).toBe(3);
  });

  it('handles deletion and an emptied field', () => {
    expect(reformatWithCaret('', 0, 'INR')).toEqual({ digits: '', text: '', caret: 0 });
    // "6,000" with the last 0 deleted: the caret sat after "6,0", two digits in.
    const del = reformatWithCaret('6,00', 3, 'INR');
    expect(del.text).toBe('600');
    expect(del.caret).toBe(2);
  });

  it('ignores a typed zero in an empty field and non-digits anywhere', () => {
    expect(reformatWithCaret('0', 1, 'INR').text).toBe('');
    expect(reformatWithCaret('5k', 2, 'INR')).toEqual({ digits: '5', text: '5', caret: 1 });
  });
});
