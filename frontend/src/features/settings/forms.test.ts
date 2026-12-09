import { describe, expect, it } from 'vitest';

import { describeDevice, type Account } from './account';
import { fieldForServerError, passwordStrength, validatePasswordForm } from './passwordForm';
import {
  isDirty,
  parseBudget,
  toChanges,
  toValues,
  validateProfile,
} from './travelProfileForm';

describe('validatePasswordForm', () => {
  it('asks for every field when empty', () => {
    expect(validatePasswordForm({ current: '', next: '', confirm: '' })).toEqual({
      current: 'Enter your current password.',
      next: 'Choose a new password.',
      confirm: 'Type the new password again.',
    });
  });

  it('enforces length, difference from the current password and a matching confirmation', () => {
    expect(validatePasswordForm({ current: 'old-pass-1', next: 'short', confirm: 'short' }).next).toMatch(/at least 8/i);
    expect(validatePasswordForm({ current: 'old-pass-1', next: 'old-pass-1', confirm: 'old-pass-1' }).next).toMatch(
      /different from your current/i,
    );
    expect(validatePasswordForm({ current: 'old-pass-1', next: 'a-new-pass-9', confirm: 'a-new-pass-8' }).confirm).toMatch(
      /do not match/i,
    );
  });

  it('is clean for a good form', () => {
    expect(validatePasswordForm({ current: 'old-pass-1', next: 'a-new-pass-9', confirm: 'a-new-pass-9' })).toEqual({});
  });
});

describe('passwordStrength', () => {
  it('grows with length and variety, and is empty for nothing', () => {
    expect(passwordStrength('').score).toBe(0);
    expect(passwordStrength('abc').label).toBe('Weak');
    expect(passwordStrength('abcdefgh').score).toBeLessThan(passwordStrength('Abcdefgh12!x').score);
    expect(passwordStrength('correct Horse battery 9 staple!').label).toBe('Strong');
  });
});

describe('fieldForServerError', () => {
  it('puts a wrong current password on its own field and a weak new one on the new field', () => {
    expect(fieldForServerError(401)).toBe('current');
    expect(fieldForServerError(400)).toBe('next');
    expect(fieldForServerError(500)).toBe('form');
    expect(fieldForServerError(undefined)).toBe('form');
  });
});

const account = (over: Partial<Account> = {}): Account => ({
  user_id: 'u1',
  name: 'Demo',
  email: 'demo@trippilot.app',
  role: 'user',
  is_active: true,
  profile: { home: { city: 'Delhi', iata: 'DEL', country_code: 'IN' }, phone: '+91 98000 00000' },
  preferences: { currency: 'INR', interests: ['food'], default_travellers: 2, default_budget: 60000 },
  ...over,
});

describe('travel profile form', () => {
  it('reads an account into form values, with defaults for a new one', () => {
    expect(toValues(account())).toEqual({
      city: 'Delhi',
      iata: 'DEL',
      currency: 'INR',
      travellers: 2,
      budget: '60000',
      interests: ['food'],
    });
    expect(toValues(account({ profile: null, preferences: null }))).toMatchObject({
      city: '',
      currency: 'INR',
      travellers: 2,
      budget: '',
      interests: [],
    });
  });

  it('validates the airport code and the budget kindly', () => {
    const base = toValues(account());
    expect(validateProfile({ ...base, iata: 'DE' }).iata).toMatch(/three letters/i);
    expect(validateProfile({ ...base, city: '', iata: 'DEL' }).city).toMatch(/add the city/i);
    expect(validateProfile({ ...base, budget: 'lots' }).budget).toMatch(/above zero/i);
    expect(validateProfile({ ...base, budget: '' })).toEqual({});
    expect(validateProfile(base)).toEqual({});
  });

  it('reads budgets with separators', () => {
    expect(parseBudget('60,000')).toBe(60000);
    expect(parseBudget(' 1 25 000 ')).toBe(125000);
    expect(parseBudget('')).toBeNaN();
  });

  it('knows when nothing has changed', () => {
    const base = toValues(account());
    expect(isDirty(base, { ...base })).toBe(false);
    expect(isDirty(base, { ...base, iata: 'del' })).toBe(false);
    expect(isDirty(base, { ...base, travellers: 3 })).toBe(true);
    expect(isDirty(base, { ...base, interests: ['food', 'beaches'] })).toBe(true);
  });

  it('builds the PATCH body, sending back what the form does not edit', () => {
    const values = { ...toValues(account()), city: ' Mumbai ', iata: 'bom', budget: '80,000', interests: ['beaches'] };
    expect(toChanges(values, account())).toEqual({
      profile: {
        home: { city: 'Mumbai', iata: 'BOM', country_code: 'IN' },
        phone: '+91 98000 00000',
      },
      preferences: { currency: 'INR', interests: ['beaches'], default_travellers: 2, default_budget: 80000 },
    });
    expect(toChanges({ ...values, city: '', iata: '', budget: '' }, account())).toMatchObject({
      profile: { home: null },
      preferences: { default_budget: null },
    });
  });
});

describe('describeDevice', () => {
  it('names a device from whatever is known', () => {
    expect(describeDevice({ browser: 'Chrome', os: 'Windows' })).toBe('Chrome on Windows');
    expect(describeDevice({ browser: 'Firefox' })).toBe('Firefox');
    expect(describeDevice({ os: 'Android' })).toBe('Android');
    expect(describeDevice({})).toBe('Unknown device');
  });
});
