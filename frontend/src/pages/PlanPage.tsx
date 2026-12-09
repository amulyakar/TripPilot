import { useReducedMotion } from 'motion/react';
import { useCallback, useEffect, useRef } from 'react';
import { useSearchParams } from 'react-router-dom';

import { useAuth } from '@/auth/AuthContext';
import { Composer } from '@/features/plan/Composer';
import { HowItWorks, TrustStrip } from '@/features/plan/Explainers';
import { focusField } from '@/features/plan/focusField';
import { Hero, HeroBackdrop } from '@/features/plan/Hero';
import { PopularRoutes } from '@/features/plan/PopularRoutes';
import { RecentTrips } from '@/features/plan/RecentTrips';
import { useProfileDefaults } from '@/features/plan/profile';
import { usePlanComposer } from '@/features/plan/usePlanComposer';
import type { FieldKey, PopularRoute } from '@/features/plan/tripForm';

/** Page width: centred, 1280 max, 16 px gutters on a phone and 32 on a desktop. */
const GUTTER = 'mx-auto w-full max-w-[1280px] px-4 md:px-8';

/**
 * The compose screen: a serif hero over the horizon, one large composer card,
 * and below the fold a bento of routes, recent trips and reassurance.
 *
 * Links can prefill it (see `planPath` in `@/lib/destinations`): `/?from=Delhi&to=Goa`
 * fills the cities, and adding `&try=1` fills everything like "Try Delhi to Goa"
 * for that route. `/?prefill=delhi-goa` is a shorthand for the Delhi to Goa example.
 */
export default function PlanPage() {
  const { user } = useAuth();
  const reduced = useReducedMotion();
  const formRef = useRef<HTMLFormElement>(null);
  const [params, setParams] = useSearchParams();

  const composer = usePlanComposer(
    useCallback((field: FieldKey | 'text') => focusField(formRef.current, field), []),
  );

  // Home city, currency, interests, travellers and budget from the profile; never over what is typed.
  const profile = useProfileDefaults();
  const { applyProfileDefaults } = composer;
  useEffect(() => {
    applyProfileDefaults(profile.draft);
  }, [profile, applyProfileDefaults]);

  const scrollToComposer = useCallback(() => {
    formRef.current?.scrollIntoView?.({ behavior: reduced ? 'auto' : 'smooth', block: 'center' });
  }, [reduced]);

  // Stable handlers, so typing in the composer does not re-render the sections below it.
  const { chooseRoute: fillRoute, tryDelhiToGoa } = composer;
  const chooseRoute = useCallback(
    (route: PopularRoute) => {
      fillRoute(route);
      scrollToComposer();
    },
    [fillRoute, scrollToComposer],
  );
  const planAnother = useCallback(() => {
    scrollToComposer();
    focusField(formRef.current, 'origin');
  }, [scrollToComposer]);
  const tryExample = useCallback(() => {
    tryDelhiToGoa();
    scrollToComposer();
  }, [tryDelhiToGoa, scrollToComposer]);

  // A link that carries a prefill: apply it once, then tidy the address bar.
  useEffect(() => {
    const prefill = params.get('prefill');
    const from = params.get('from');
    const to = params.get('to');
    const fillAll = params.get('try') === '1';
    if (!prefill && !from && !to && !fillAll) return;
    if (prefill === 'delhi-goa') composer.tryDelhiToGoa();
    else if (fillAll) composer.fillExample(from || undefined, to || undefined);
    else composer.setCities(from ?? '', to ?? '');
    setParams({}, { replace: true });
    // `composer` is rebuilt every render; the link is the only trigger.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params]);

  return (
    <div className="relative">
      <section aria-labelledby="plan-title" className="relative isolate pb-10 pt-8 sm:pt-12 lg:pt-16">
        <HeroBackdrop />
        <div className={GUTTER}>
          <Hero name={user?.name} />
          <Composer composer={composer} formRef={formRef} className="mx-auto mt-9 max-w-[960px]" />
        </div>
      </section>

      <div className={`${GUTTER} pb-20`}>
        <div className="grid gap-10 xl:grid-cols-12 xl:gap-x-6">
          <div className="xl:col-span-8">
            <PopularRoutes onChoose={chooseRoute} home={profile.home} />
          </div>
          <div className="xl:col-span-4">
            <RecentTrips onTryExample={tryExample} onPlanAnother={planAnother} />
          </div>
          <div className="xl:col-span-12">
            <HowItWorks />
          </div>
          <div className="xl:col-span-12">
            <TrustStrip />
          </div>
        </div>
      </div>
    </div>
  );
}
