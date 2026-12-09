/**
 * The composer's behaviour: what the fields hold, which errors are showing,
 * and how a submit becomes a trip.
 *
 * Errors are kind by construction. A field only shows its problem after it has
 * been visited (blurred) or after someone has pressed "Plan my trip", and
 * nothing here ever stops a keystroke.
 */

import { useCallback, useMemo, useRef, useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';

import { errorMessage } from '@/api/client';
import { useCreateWorkflow } from '@/api/hooks';

import {
  applyRoute,
  delhiToGoaDraft,
  draftToRequest,
  POPULAR_ROUTES,
  emptyDraft,
  firstInvalid,
  perDayHint,
  toggleInterest,
  validateDraft,
  validateText,
  type FieldKey,
  type PlanDraft,
  type PopularRoute,
} from './tripForm';

export type ComposerMode = 'form' | 'text';
type Touched = Partial<Record<FieldKey | 'text', boolean>>;

export function usePlanComposer(onInvalid?: (field: FieldKey | 'text') => void) {
  const navigate = useNavigate();
  const mutation = useCreateWorkflow();
  // `useMutation` hands back a new object every render; its methods are stable.
  const { mutate, reset, isPending, isError, error } = mutation;
  const create = useMemo(() => ({ mutate, reset, isPending, isError, error }), [mutate, reset, isPending, isError, error]);

  const [mode, setMode] = useState<ComposerMode>('form');
  const [draft, setDraft] = useState<PlanDraft>(emptyDraft);
  const [text, setTextState] = useState('');
  const [touched, setTouched] = useState<Touched>({});
  const [submitted, setSubmitted] = useState(false);
  /** Bumped when a prefill lands, so the card can acknowledge it. */
  const [prefillCount, setPrefillCount] = useState(0);

  /** Fields that someone (or a prefill) has set; profile defaults never overwrite these. */
  const owned = useRef(new Set<keyof PlanDraft>());
  const own = useCallback((...keys: (keyof PlanDraft)[]) => keys.forEach((key) => owned.current.add(key)), []);

  const errors = useMemo(() => validateDraft(draft), [draft]);
  const textError = useMemo(() => validateText(text), [text]);

  const clearSubmitError = useCallback(() => {
    if (create.isError) create.reset();
  }, [create]);

  const patch = useCallback(
    (changes: Partial<PlanDraft>) => {
      own(...(Object.keys(changes) as (keyof PlanDraft)[]));
      setDraft((current) => ({ ...current, ...changes }));
      clearSubmitError();
    },
    [clearSubmitError, own],
  );

  /**
   * Fill from the profile: only the fields it provides, and only those nobody
   * has touched yet. Safe to call again when a fresher profile arrives.
   */
  const applyProfileDefaults = useCallback((defaults: Partial<PlanDraft>) => {
    setDraft((current) => {
      const next: Record<string, unknown> = { ...current };
      let changed = false;
      for (const [key, value] of Object.entries(defaults) as [keyof PlanDraft, unknown][]) {
        if (owned.current.has(key) || JSON.stringify(current[key]) === JSON.stringify(value)) continue;
        next[key] = value;
        changed = true;
      }
      return changed ? (next as unknown as PlanDraft) : current;
    });
  }, []);

  const touch = useCallback((field: FieldKey | 'text') => {
    setTouched((current) => (current[field] ? current : { ...current, [field]: true }));
  }, []);

  const setText = useCallback(
    (value: string) => {
      setTextState(value);
      clearSubmitError();
    },
    [clearSubmitError],
  );

  const swapCities = useCallback(() => {
    own('origin', 'destination');
    setDraft((current) => ({ ...current, origin: current.destination, destination: current.origin }));
    clearSubmitError();
  }, [clearSubmitError, own]);

  const setInterest = useCallback(
    (label: string, on: boolean) => {
      own('interests');
      setDraft((current) => ({ ...current, interests: toggleInterest(current.interests, label, on) }));
      clearSubmitError();
    },
    [clearSubmitError, own],
  );

  /**
   * Fill everything (three weeks out, four nights, two travellers, INR 60,000) for
   * the given route, and start from a clean slate of messages.
   */
  const fillExample = useCallback(
    (origin = 'Delhi', destination = 'Goa') => {
      own('origin', 'destination', 'dates', 'travellers', 'currency', 'budget', 'interests');
      const example = delhiToGoaDraft();
      const known = POPULAR_ROUTES.find(
        (route) =>
          route.origin.toLowerCase() === origin.toLowerCase() &&
          route.destination.toLowerCase() === destination.toLowerCase(),
      );
      setMode('form');
      // The example fills the trip, not the taste: a style someone already chose stays.
      setDraft((current) => ({
        ...example,
        origin,
        destination,
        interests: known && known.interests.length ? known.interests : example.interests,
        style: current.style,
      }));
      setTouched({});
      setSubmitted(false);
      setPrefillCount((n) => n + 1);
      create.reset();
    },
    [create, own],
  );

  /** "Try Delhi to Goa". */
  const tryDelhiToGoa = useCallback(() => fillExample('Delhi', 'Goa'), [fillExample]);

  /** A popular route: fill the cities (and interests, if none), keep the rest. */
  const chooseRoute = useCallback(
    (route: PopularRoute) => {
      own('origin', 'destination', 'interests');
      setMode('form');
      setDraft((current) => applyRoute(current, route));
      setTouched((current) => ({ ...current, origin: false, destination: false }));
      setPrefillCount((n) => n + 1);
      create.reset();
    },
    [create, own],
  );

  /** Fill only cities, e.g. from a link (`/?from=Delhi&to=Goa`). */
  const setCities = useCallback(
    (origin: string, destination: string) => {
      if (origin) own('origin');
      if (destination) own('destination');
      setMode('form');
      setDraft((current) => ({
        ...current,
        origin: origin || current.origin,
        destination: destination || current.destination,
      }));
      setPrefillCount((n) => n + 1);
    },
    [own],
  );

  const submit = useCallback(
    (event?: FormEvent) => {
      event?.preventDefault();
      if (create.isPending) return;
      setSubmitted(true);

      let request: string;
      if (mode === 'text') {
        if (validateText(text)) {
          onInvalid?.('text');
          return;
        }
        request = text.trim();
      } else {
        const invalid = firstInvalid(validateDraft(draft));
        if (invalid) {
          onInvalid?.(invalid);
          return;
        }
        request = draftToRequest(draft);
      }

      create.mutate(request, {
        onSuccess: (workflowId) => navigate(`/trips/${workflowId}`),
      });
    },
    [create, draft, mode, navigate, onInvalid, text],
  );

  const shows = (field: FieldKey | 'text') => submitted || Boolean(touched[field]);

  return {
    mode,
    setMode,
    draft,
    patch,
    text,
    setText,
    touch,
    swapCities,
    setInterest,
    tryDelhiToGoa,
    fillExample,
    chooseRoute,
    setCities,
    applyProfileDefaults,
    submit,
    prefillCount,
    hint: perDayHint(draft),
    /** The error to show under each field right now (undefined when none or not yet earned). */
    errors: Object.fromEntries(
      (Object.keys(errors) as FieldKey[]).filter(shows).map((key) => [key, errors[key]]),
    ) as Partial<Record<FieldKey, string>>,
    textError: shows('text') && textError ? textError : undefined,
    pending: create.isPending,
    /** The API's own words (the guard's 400 message, or "cannot reach the server"). */
    submitError: create.isError ? errorMessage(create.error, 'We could not start this trip. Please try again.') : null,
  };
}

export type PlanComposer = ReturnType<typeof usePlanComposer>;
