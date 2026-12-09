import {
  Building2,
  Compass,
  Flower2,
  Landmark,
  MapPin,
  Mountain,
  Music,
  ShoppingBag,
  TreePine,
  Umbrella,
  Users,
  Utensils,
  type LucideIcon,
} from 'lucide-react';
import { useState, type FormEvent } from 'react';

import { errorMessage } from '@/api/client';
import {
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  Chip,
  Field,
  Input,
  NumberStepper,
  Select,
  Skeleton,
  toast,
} from '@/ui';

import {
  CURRENCY_OPTIONS,
  INTEREST_OPTIONS,
  useAccount,
  useUpdateAccount,
  type Account,
} from './account';
import { isDirty, toChanges, toValues, validateProfile, type ProfileValues } from './travelProfileForm';

const titleCase = (text: string) => text[0].toUpperCase() + text.slice(1);

const INTEREST_ICONS: Record<string, LucideIcon> = {
  beaches: Umbrella,
  food: Utensils,
  history: Landmark,
  museums: Building2,
  nature: TreePine,
  adventure: Mountain,
  shopping: ShoppingBag,
  nightlife: Music,
  temples: Flower2,
  family: Users,
};

function ProfileForm({ account }: { account: Account }) {
  const initial = toValues(account);
  const [values, setValues] = useState<ProfileValues>(initial);
  const [submitted, setSubmitted] = useState(false);
  const update = useUpdateAccount();

  const errors = validateProfile(values);
  const dirty = isDirty(values, initial);
  const set = <K extends keyof ProfileValues>(key: K, value: ProfileValues[K]) =>
    setValues((previous) => ({ ...previous, [key]: value }));

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setSubmitted(true);
    if (Object.keys(errors).length > 0) return;
    try {
      await update.mutateAsync(toChanges(values, account));
      setSubmitted(false);
      toast.success('Travel profile saved', { description: 'New trips will start with these choices.' });
    } catch (error) {
      toast.error('Could not save your travel profile', { description: errorMessage(error) });
    }
  }

  const shown = (key: 'city' | 'iata' | 'budget') => (submitted ? errors[key] : undefined);

  return (
    <form onSubmit={onSubmit} noValidate aria-label="Travel profile" className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <Field label="Home city" error={shown('city')} hint="Where you usually fly from.">
          <Input
            value={values.city}
            onChange={(e) => set('city', e.target.value)}
            placeholder="Delhi"
            autoComplete="address-level2"
            leftIcon={<MapPin aria-hidden className="size-4" />}
          />
        </Field>
        <Field label="Airport code" error={shown('iata')} hint="Three letters.">
          <Input
            value={values.iata}
            onChange={(e) => set('iata', e.target.value.toUpperCase().slice(0, 3))}
            placeholder="DEL"
            maxLength={3}
            autoCapitalize="characters"
            className="[&_input]:font-mono [&_input]:uppercase [&_input]:tracking-widest"
          />
        </Field>
      </div>

      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Default currency">
          <Select
            value={values.currency}
            onValueChange={(currency) => set('currency', currency)}
            options={CURRENCY_OPTIONS}
            aria-label="Default currency"
          />
        </Field>
        <div>
          <p className="mb-1.5 text-sm font-medium text-fg">Default travellers</p>
          <NumberStepper
            label="Default travellers"
            value={values.travellers}
            onValueChange={(travellers) => set('travellers', travellers)}
            min={1}
            max={9}
            unit={values.travellers === 1 ? 'traveller' : 'travellers'}
          />
        </div>
      </div>

      <Field label="Usual budget" error={shown('budget')} hint="A starting point for the trip form. Leave it empty if it varies.">
        <Input
          inputMode="numeric"
          value={values.budget}
          onChange={(e) => set('budget', e.target.value)}
          placeholder="60000"
          leftIcon={<span className="font-mono text-xs">{values.currency}</span>}
        />
      </Field>

      <fieldset>
        <legend className="mb-2 text-sm font-medium text-fg">Interests</legend>
        <div className="flex flex-wrap gap-2" role="group" aria-label="Interests">
          {INTEREST_OPTIONS.map((interest) => (
            <Chip
              key={interest}
              icon={INTEREST_ICONS[interest]}
              selected={values.interests.includes(interest)}
              onSelectedChange={(selected) =>
                set(
                  'interests',
                  selected ? [...values.interests, interest] : values.interests.filter((i) => i !== interest),
                )
              }
            >
              {titleCase(interest)}
            </Chip>
          ))}
        </div>
      </fieldset>

      <div className="flex flex-wrap items-center gap-3">
        <Button type="submit" variant="primary" loading={update.isPending} disabled={!dirty}>
          Save travel profile
        </Button>
        {dirty ? (
          <Button
            type="button"
            variant="ghost"
            onClick={() => {
              setValues(initial);
              setSubmitted(false);
            }}
          >
            Reset
          </Button>
        ) : null}
      </div>
    </form>
  );
}

/**
 * Home airport, default currency, party size, budget and interests, saved to the
 * account and used to prefill the trip form. Hidden when the server does not
 * return a profile at all; a calm note when the request fails.
 */
export function TravelProfileCard() {
  const account = useAccount();
  const data = account.data;

  // An older server answers /me without a profile: there is nothing to edit.
  if (data && data.profile === undefined && data.preferences === undefined) return null;

  return (
    <Card data-testid="travel-profile">
      <CardHeader>
        <CardTitle>Travel profile</CardTitle>
        <CardDescription>
          What TripPilot should assume when you plan. The trip form starts from these, and you can change any of it there.
        </CardDescription>
      </CardHeader>
      <CardContent>
        {account.isLoading ? (
          <div className="space-y-4" role="status" aria-label="Loading your travel profile">
            <Skeleton className="h-11 w-full" />
            <Skeleton className="h-11 w-full" />
            <Skeleton className="h-24 w-full" />
          </div>
        ) : account.isError || !data ? (
          <div className="flex items-start gap-3 rounded-md border border-line/15 bg-surface-2/40 p-4">
            <Compass aria-hidden className="mt-0.5 size-5 shrink-0 text-fg-3" />
            <div className="min-w-0 flex-1">
              <p className="text-sm font-medium text-fg">Travel profile not available</p>
              <p className="mt-0.5 text-[13px] text-fg-3">
                We could not load it just now. You can still plan trips and fill in the form by hand.
              </p>
              <Button variant="link" className="mt-2 text-[13px]" onClick={() => void account.refetch()}>
                Try again
              </Button>
            </div>
          </div>
        ) : (
          <ProfileForm key={JSON.stringify([data.profile, data.preferences])} account={data} />
        )}
      </CardContent>
    </Card>
  );
}
