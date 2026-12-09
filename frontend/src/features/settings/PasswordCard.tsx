import { useMutation } from '@tanstack/react-query';
import axios from 'axios';
import { Eye, EyeOff, KeyRound } from 'lucide-react';
import { useState, type FormEvent } from 'react';

import { api, errorMessage } from '@/api/client';
import { cn } from '@/lib/cn';
import {
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  Field,
  Input,
  Progress,
  toast,
} from '@/ui';

import {
  fieldForServerError,
  passwordStrength,
  validatePasswordForm,
  type PasswordErrors,
  type PasswordValues,
} from './passwordForm';

const EMPTY: PasswordValues = { current: '', next: '', confirm: '' };

const STRENGTH_TONE = { 1: 'danger', 2: 'warning', 3: 'info', 4: 'success' } as const;

export function PasswordCard() {
  const [values, setValues] = useState<PasswordValues>(EMPTY);
  const [touched, setTouched] = useState<Partial<Record<keyof PasswordValues, boolean>>>({});
  const [submitted, setSubmitted] = useState(false);
  const [serverError, setServerError] = useState<{ field: keyof PasswordValues | 'form'; message: string } | null>(
    null,
  );
  const [reveal, setReveal] = useState(false);

  const change = useMutation({
    mutationFn: async () => {
      await api.post('/api/auth/password', { current_password: values.current, new_password: values.next });
    },
  });

  const errors: PasswordErrors = validatePasswordForm(values);
  const shown = (field: keyof PasswordValues): string | undefined => {
    if (serverError?.field === field) return serverError.message;
    return submitted || touched[field] ? errors[field] : undefined;
  };
  const strength = passwordStrength(values.next);

  const set = (field: keyof PasswordValues) => (event: React.ChangeEvent<HTMLInputElement>) => {
    setValues((previous) => ({ ...previous, [field]: event.target.value }));
    if (serverError && (serverError.field === field || serverError.field === 'form')) setServerError(null);
  };
  const blur = (field: keyof PasswordValues) => () => setTouched((previous) => ({ ...previous, [field]: true }));

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setSubmitted(true);
    setServerError(null);
    if (Object.keys(errors).length > 0) return;

    try {
      await change.mutateAsync();
    } catch (error) {
      const status = axios.isAxiosError(error) ? error.response?.status : undefined;
      setServerError({ field: fieldForServerError(status), message: errorMessage(error, 'The password could not be changed.') });
      return;
    }

    // The server signs every OTHER device out and keeps this one signed in.
    toast.success('Password changed', {
      description: 'Your other devices were signed out. You stay signed in here.',
    });
    setValues(EMPTY);
    setTouched({});
    setSubmitted(false);
  }

  const type = reveal ? 'text' : 'password';
  const toggle = (
    <button
      type="button"
      onClick={() => setReveal((v) => !v)}
      aria-label={reveal ? 'Hide passwords' : 'Show passwords'}
      aria-pressed={reveal}
      className="grid size-8 place-items-center rounded-full text-fg-3 transition-colors hover:bg-surface-3 hover:text-fg"
    >
      {reveal ? <EyeOff aria-hidden className="size-4" /> : <Eye aria-hidden className="size-4" />}
    </button>
  );

  return (
    <Card>
      <CardHeader>
        <CardTitle>Change password</CardTitle>
        <CardDescription>
          After you change it, your other devices are signed out, so a leaked password stops working everywhere.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={onSubmit} noValidate className="space-y-4" aria-label="Change password">
          <Field label="Current password" error={shown('current')}>
            <Input
              type={type}
              autoComplete="current-password"
              value={values.current}
              onChange={set('current')}
              onBlur={blur('current')}
              rightSlot={toggle}
              leftIcon={<KeyRound aria-hidden className="size-4" />}
            />
          </Field>

          <Field
            label="New password"
            error={shown('next')}
            hint={!shown('next') ? 'At least 8 characters. A longer phrase beats clever symbols.' : undefined}
          >
            <Input
              type={type}
              autoComplete="new-password"
              value={values.next}
              onChange={set('next')}
              onBlur={blur('next')}
            />
          </Field>
          {strength.score > 0 ? (
            <div className="-mt-2 flex items-center gap-3" aria-live="polite">
              <Progress
                value={strength.score * 25}
                tone={STRENGTH_TONE[strength.score as 1 | 2 | 3 | 4]}
                className="h-1.5 flex-1"
                aria-label="Password strength"
              />
              <p className={cn('w-12 text-right font-mono text-2xs uppercase tracking-wider text-fg-3')}>
                {strength.label}
              </p>
            </div>
          ) : null}

          <Field label="Confirm new password" error={shown('confirm')}>
            <Input
              type={type}
              autoComplete="new-password"
              value={values.confirm}
              onChange={set('confirm')}
              onBlur={blur('confirm')}
            />
          </Field>

          {serverError?.field === 'form' ? (
            <p role="alert" className="rounded-md border border-danger/25 bg-danger/[0.06] px-3 py-2 text-sm text-danger">
              {serverError.message}
            </p>
          ) : null}

          <Button type="submit" variant="primary" loading={change.isPending} className="w-full sm:w-auto">
            Change password
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}
