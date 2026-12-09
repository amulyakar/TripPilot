import { AlertCircle, Eye, EyeOff, Lock, Mail } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { Link, Navigate, useLocation } from 'react-router-dom';

import { errorMessage } from '@/api/client';
import { AuthLayout } from '@/app/AuthLayout';
import { Splash } from '@/app/ProtectedRoute';
import { useAuth } from '@/auth/AuthContext';
import { Button, Field, Input } from '@/ui';

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

interface LocationState {
  from?: { pathname?: string; search?: string; hash?: string };
}

export const DEMO_ACCOUNT = { email: 'demo@trippilot.app', password: 'AgentFlowDemo2026' };

export default function LoginPage() {
  const { user, loading, login } = useAuth();
  const location = useLocation();
  const from = (location.state as LocationState | null)?.from;
  const destination = from?.pathname ? `${from.pathname}${from.search ?? ''}${from.hash ?? ''}` : '/';

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [show, setShow] = useState(false);
  const [touched, setTouched] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [serverError, setServerError] = useState<string | null>(null);

  if (loading) return <Splash />;
  if (user) return <Navigate to={destination} replace />;

  const emailError = touched && !email.trim() ? 'Enter your email.' : touched && !EMAIL.test(email.trim()) ? 'That does not look like an email address.' : undefined;
  const passwordError = touched && !password ? 'Enter your password.' : undefined;

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setTouched(true);
    setServerError(null);
    if (!EMAIL.test(email.trim()) || !password) return;
    setSubmitting(true);
    try {
      await login(email.trim(), password);
    } catch (error) {
      setServerError(errorMessage(error, 'We could not sign you in. Check your details and try again.'));
      setSubmitting(false);
    }
  }

  return (
    <AuthLayout
      title="Welcome back"
      subtitle="Sign in to pick up your trips."
      footer={
        <p>
          New here?{' '}
          <Link to="/register" className="font-medium text-brand underline-offset-4 hover:underline">
            Create an account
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

        <Field label="Password" error={passwordError}>
          <Input
            type={show ? 'text' : 'password'}
            name="password"
            autoComplete="current-password"
            placeholder="Your password"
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

        <Button type="submit" variant="primary" size="lg" loading={submitting} className="mt-1 w-full">
          {submitting ? 'Signing in' : 'Sign in'}
        </Button>

        {import.meta.env.DEV ? (
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="w-full"
            onClick={() => {
              setEmail(DEMO_ACCOUNT.email);
              setPassword(DEMO_ACCOUNT.password);
              setServerError(null);
            }}
          >
            Use the demo account
          </Button>
        ) : null}
      </form>
    </AuthLayout>
  );
}
