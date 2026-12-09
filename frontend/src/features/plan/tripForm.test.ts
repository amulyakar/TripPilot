import { describe, expect, it } from 'vitest';

import { parseTripRequest } from '@/api/travel';

import {
  applyRoute,
  delhiToGoaDraft,
  draftToRequest,
  emptyDraft,
  firstInvalid,
  perDayHint,
  POPULAR_ROUTES,
  toggleInterest,
  validateDraft,
  validateText,
  type PlanDraft,
} from './tripForm';

const TODAY = '2026-11-15';

function valid(over: Partial<PlanDraft> = {}): PlanDraft {
  return {
    origin: 'Delhi',
    destination: 'Goa',
    dates: { from: '2026-12-20', to: '2026-12-24' },
    travellers: 2,
    currency: 'INR',
    budget: '60000',
    interests: ['Food', 'Beaches'],
    style: 'balanced',
    ...over,
  };
}

describe('the draft', () => {
  it('starts on budget-friendly', () => {
    expect(emptyDraft().style).toBe('balanced');
  });
});

describe('validateDraft', () => {
  it('accepts a complete draft', () => {
    expect(validateDraft(valid(), TODAY)).toEqual({});
  });

  it('asks for each missing field, kindly', () => {
    const errors = validateDraft(emptyDraft(), TODAY);
    expect(errors.origin).toBe('Where are you leaving from?');
    expect(errors.destination).toBe('Where would you like to go?');
    expect(errors.dates).toBe('Choose your travel dates.');
    expect(errors.budget).toMatch(/total budget/i);
    expect(errors.travellers).toBeUndefined();
  });

  it('rejects the same city on both ends, ignoring case and spaces', () => {
    expect(validateDraft(valid({ origin: 'goa', destination: ' Goa ' }), TODAY).destination).toMatch(
      /where you are leaving from/i,
    );
  });

  it('checks the dates in order: missing return, past, order, length', () => {
    expect(validateDraft(valid({ dates: { from: '2026-12-20' } }), TODAY).dates).toBe(
      'Now choose a return date.',
    );
    expect(validateDraft(valid({ dates: { from: '2026-11-01', to: '2026-11-05' } }), TODAY).dates).toBe(
      "Departure can't be in the past.",
    );
    expect(validateDraft(valid({ dates: { from: '2026-12-20', to: '2026-12-20' } }), TODAY).dates).toBe(
      'Return must be after departure.',
    );
    expect(validateDraft(valid({ dates: { from: '2026-12-20', to: '2026-12-19' } }), TODAY).dates).toBe(
      'Return must be after departure.',
    );
    expect(validateDraft(valid({ dates: { from: '2026-12-01', to: '2026-12-23' } }), TODAY).dates).toBe(
      'Trips are limited to 21 nights; this one is 22.',
    );
    expect(validateDraft(valid({ dates: { from: '2026-12-01', to: '2026-12-22' } }), TODAY).dates).toBeUndefined();
  });

  it('allows departing today', () => {
    expect(validateDraft(valid({ dates: { from: TODAY, to: '2026-11-18' } }), TODAY).dates).toBeUndefined();
  });

  it('keeps travellers between 1 and 9', () => {
    expect(validateDraft(valid({ travellers: 0 }), TODAY).travellers).toBeDefined();
    expect(validateDraft(valid({ travellers: 10 }), TODAY).travellers).toBeDefined();
    expect(validateDraft(valid({ travellers: 9 }), TODAY).travellers).toBeUndefined();
    expect(validateDraft(valid({ travellers: 1 }), TODAY).travellers).toBeUndefined();
  });

  it('needs a budget above zero', () => {
    expect(validateDraft(valid({ budget: '' }), TODAY).budget).toBeDefined();
    expect(validateDraft(valid({ budget: '0' }), TODAY).budget).toBeDefined();
    expect(validateDraft(valid({ budget: '1' }), TODAY).budget).toBeUndefined();
  });

  it('reports the first invalid field in screen order', () => {
    expect(firstInvalid(validateDraft(emptyDraft(), TODAY))).toBe('origin');
    expect(firstInvalid(validateDraft(valid({ budget: '' }), TODAY))).toBe('budget');
    expect(firstInvalid({})).toBeNull();
  });
});

describe('validateText', () => {
  it('needs something, and no more than 8,000 characters', () => {
    expect(validateText('   ')).toMatch(/where you want to go/i);
    expect(validateText('A week in Jaipur')).toBeNull();
    expect(validateText('x'.repeat(8000))).toBeNull();
    expect(validateText('x'.repeat(8001))).toMatch(/8,000 characters/);
  });
});

describe('draftToRequest', () => {
  it('writes the contract sentence, interests lower-case in canonical order', () => {
    expect(draftToRequest(valid())).toBe(
      'Plan a trip from Delhi to Goa, departing 2026-12-20 and returning 2026-12-24, ' +
        'for 2 travellers with a total budget of INR 60000. Interests: beaches, food. Style: budget-friendly.',
    );
  });

  it('writes the chosen style last, and reads it back', () => {
    for (const [style, word] of [
      ['cheapest', 'cheapest'],
      ['balanced', 'budget-friendly'],
      ['luxury', 'luxury'],
    ] as const) {
      const sentence = draftToRequest(valid({ style }));
      expect(sentence.endsWith(` Interests: beaches, food. Style: ${word}.`)).toBe(true);
      expect(parseTripRequest(sentence)?.style).toBe(style);
    }
  });

  it('leaves the interests sentence out when none are chosen, and reads back through the parser', () => {
    const sentence = draftToRequest(valid({ interests: [], travellers: 1, currency: 'USD', budget: '1500' }));
    expect(sentence).toBe(
      'Plan a trip from Delhi to Goa, departing 2026-12-20 and returning 2026-12-24, ' +
        'for 1 traveller with a total budget of USD 1500. Style: budget-friendly.',
    );
    expect(parseTripRequest(sentence)).toMatchObject({ origin: 'Delhi', destination: 'Goa', budget: 1500 });
  });
});

describe('perDayHint', () => {
  it('divides the budget over the days of the trip', () => {
    const hint = perDayHint(valid());
    expect(hint).toMatchObject({ days: 5, perDay: 12000 });
    expect(hint?.text).toBe('about INR 12,000 a day');
  });

  it('is null until there are dates and a budget', () => {
    expect(perDayHint(valid({ dates: {} }))).toBeNull();
    expect(perDayHint(valid({ budget: '' }))).toBeNull();
    expect(perDayHint(valid({ dates: { from: '2026-12-20', to: '2026-12-20' } }))).toBeNull();
  });
});

describe('prefills', () => {
  it('"Try Delhi to Goa" is three weeks out, four nights, two travellers, INR 60,000', () => {
    const draft = delhiToGoaDraft(TODAY);
    expect(draft).toEqual({
      origin: 'Delhi',
      destination: 'Goa',
      dates: { from: '2026-12-06', to: '2026-12-10' },
      travellers: 2,
      currency: 'INR',
      budget: '60000',
      interests: ['Beaches', 'Food'],
      style: 'balanced',
    });
    expect(validateDraft(draft, TODAY)).toEqual({});
  });

  it('a route fills the cities and keeps what was already entered', () => {
    const route = POPULAR_ROUTES[2];
    const filled = applyRoute(valid({ interests: ['Nature'] }), route);
    expect(filled).toMatchObject({ origin: 'Delhi', destination: 'Jaipur', budget: '60000', interests: ['Nature'] });
    expect(applyRoute(emptyDraft(), route).interests).toEqual(['History', 'Shopping']);
  });

  it('offers the four popular routes from the brief', () => {
    expect(POPULAR_ROUTES.map((r) => `${r.origin} to ${r.destination}`)).toEqual([
      'Delhi to Goa',
      'Mumbai to Bengaluru',
      'Delhi to Jaipur',
      'Mumbai to Goa',
    ]);
  });
});

describe('toggleInterest', () => {
  it('adds once and removes cleanly', () => {
    expect(toggleInterest([], 'Food', true)).toEqual(['Food']);
    expect(toggleInterest(['Food'], 'Food', true)).toEqual(['Food']);
    expect(toggleInterest(['Food', 'Nature'], 'Food', false)).toEqual(['Nature']);
  });
});
