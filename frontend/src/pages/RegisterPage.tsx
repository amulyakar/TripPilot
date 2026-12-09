import { AlertCircle, Eye, EyeOff, Lock, Mail, User } from 'lucide-react';
import { useMemo, useState, type FormEvent } from 'react';
import { Link, Navigate } from 'react-router-dom';

import { errorMessage } from '@/api/client';
import { AuthLayout } from '@/app/AuthLayout';
import { Splash } from '@/app/ProtectedRoute';
import { useAuth } from '@/auth/AuthContext';
import { cn } from '@/lib/cn';
import { Button, Field, Input } from '@/ui';

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const COMMON = new Set(['password', 'password1', 'password123', '12345678', '123456789', 'qwerty123', 'welcome1', 'changeme']);

export interface PasswordStrength {
  /** 0 to 4. */
  score: number;
  label: string;
  hint: string;
}

/** A gentle strength read for the hint. The server has the final say (8 or more, not a common password). */
export function passwordStrength(password: string): PasswordStrength {
  if (!password) return { score: 0, label: '', hint: 'Use 8 or more characters. A short phrase works well.' };
  if (password.length < 8) return { score: 1, label: 'Too short', hint: `${8 - password.length} more character${8 - password.length === 1 ? '' : 's'} to go.` };
  if (COMMON.has(password.toLowerCase())) return { score: 1, label: 'Too common', hint: 'That one is on every guess list. Try something of your own.' };
  const classes = [/[a-z]/, /[A-Z]/, /\d/, /[^A-Za-z0-9]/].filter((re) => re.test(password)).length;
  let score = 2;
  if (password.length >= 12 && classes >= 2) score = 3;
  if (password.length >= 14 && classes >= 3) score = 4;
  if (password.length < 12 && classes >= 3) score = 3;
  const label = ['', 'Weak', 'Okay', 'Good', 'Strong'][score];
  const hint = score >= 3 ? 'Nice and long.' : 'Longer is stronger. Add a word or a number.';
  return { score, label, hint };
}

const BAR = ['', 'bg-danger', 'bg-warning', 'bg-teal', 'bg-success'];

export default function RegisterPage() {
  const { user, loading, register } = useAuth();
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [show, setShow] = useState(false);
  const [touched, setTouched] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [serverError, setServerError] = useState<string | null>(null);
  const strength = useMemo(() => passwordStrength(password), [password]);

  if (loading) return <Splash />;
  if (user) return <Navigate to="/" replace />;

  const nameError = touched && !name.trim() ? 'Tell us what to call you.' : undefined;
  const emailError = touched && !EMAIL.test(email.trim()) ? 'Enter a valid email address.' : undefined;
  const passwordError = touched && password.length < 8 ? 'Use at least 8 characters.' : undefined;

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setTouched(true);
    setServerError(null);
    if (!name.trim() || !EMAIL.test(email.trim()) || password.length < 8) return;
    setSubmitting(true);
    try {
      await register(name.trim(), email.trim(), password);
    } catch (error) {
      setServerError(errorMessage(error, 'We could not create your account. Please try again.'));
      setSubmitting(false);
    }
  }

  return (
    <AuthLayout
      title="Create your account"
      subtitle="It takes a minute. Your first trip is next."
      footer={
        <p>
          Already have an account?{' '}
          <Link to="/login" className="font-medium text-brand underline-offset-4 hover:underline">
            Sign in
          </Link>
        </p>
      }
    >
      <form onSubmit={onSubmit} noValidate className="grid gap-5">
        {serverError ? (
          <div role="alert" className="flex items-start gap-2.5 rounded-md border border-danger/30 bg-danger/10 px-3.5 py-3 text-sm text-fg">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-danger" aria-hidden />
            <span>{serverError}</span>
          </div>
        ) : null}

        <Field label="Name" error={nameError}>
          <Input
            name="name"
            autoComplete="name"
            placeholder="Asha Rao"
            leftIcon={User}
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </Field>

        <Field label="Email" error={emailError}>
          <Input
            type="email"
            name="email"
            autoComplete="email"
            inputMode="email"
            placeholder="you@example.com"
            leftIcon={Mail}
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        </Field>

        <div>
          <Field label="Password" error={passwordError}>
            <Input
              type={show ? 'text' : 'password'}
              name="password"
              autoComplete="new-password"
              placeholder="At least 8 characters"
              leftIcon={Lock}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              rightSlot={
                <button
                  type="button"
                  onClick={() => setShow((s) => !s)}
                  aria-label={show ? 'Hide password' : 'Show password'}
                  aria-pressed={show}
                  className="-mr-2 flex h-10 w-10 items-center justify-center rounded-full text-fg-3 transition-colors hover:bg-surface-3 hover:text-fg"
                >
                  {show ? <EyeOff className="h-4 w-4" aria-hidden /> : <Eye className="h-4 w-4" aria-hidden />}
                </button>
              }
            />
          </Field>
          <div className="mt-2.5" aria-live="polite">
            <div className="flex gap-1.5" aria-hidden>
              {[1, 2, 3, 4].map((i) => (
                <span
                  key={i}
                  className={cn('h-1 flex-1 rounded-full transition-colors duration-300', i <= strength.score ? BAR[strength.score] : 'bg-surface-3')}
                />
              ))}
            </div>
            <p className="mt-2 text-[13px] leading-5 text-fg-3">
              {strength.label ? <span className="font-medium text-fg-2">{strength.label}. </span> : null}
              {strength.hint}
            </p>
          </div>
        </div>

        <Button type="submit" variant="primary" size="lg" loading={submitting} className="mt-1 w-full">
          {submitting ? 'Creating your account' : 'Create account'}
        </Button>
      </form>
    </AuthLayout>
  );
}
