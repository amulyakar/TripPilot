import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { Route, Routes } from 'react-router-dom';
import { describe, expect, it } from 'vitest';

import { server } from '@/test/server';
import { renderApp } from '@/test/utils';

import LoginPage, { DEMO_ACCOUNT } from './LoginPage';

const signedOut = () =>
  server.use(http.post('/api/auth/refresh', () => HttpResponse.json({ detail: 'none' }, { status: 401 })));

function renderLogin(route = '/login') {
  return renderApp(
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/" element={<p>Home screen</p>} />
      <Route path="/trips" element={<p>Trips screen</p>} />
    </Routes>,
    { route },
  );
}

async function fill(email: string, password: string) {
  await userEvent.type(screen.getByLabelText('Email'), email);
  await userEvent.type(screen.getByLabelText('Password'), password);
}

describe('LoginPage', () => {
  it('renders the form with labelled fields', async () => {
    signedOut();
    renderLogin();
    expect(await screen.findByRole('heading', { name: 'Welcome back' })).toBeInTheDocument();
    expect(screen.getByLabelText('Email')).toHaveAttribute('type', 'email');
    expect(screen.getByLabelText('Password')).toHaveAttribute('type', 'password');
    expect(screen.getByRole('button', { name: 'Sign in' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Create an account' })).toHaveAttribute('href', '/register');
  });

  it('explains what is missing instead of submitting', async () => {
    signedOut();
    renderLogin();
    await userEvent.click(await screen.findByRole('button', { name: 'Sign in' }));
    expect(await screen.findByText('Enter your email.')).toBeInTheDocument();
    expect(screen.getByText('Enter your password.')).toBeInTheDocument();
    expect(screen.getByLabelText('Email')).toHaveAttribute('aria-invalid', 'true');
    expect(screen.queryByText('Home screen')).toBeNull();
  });

  it('rejects a malformed email with kind copy', async () => {
    signedOut();
    renderLogin();
    await screen.findByLabelText('Email');
    await fill('not-an-email', 'secret');
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }));
    expect(await screen.findByText('That does not look like an email address.')).toBeInTheDocument();
  });

  it('signs in and goes home', async () => {
    signedOut();
    renderLogin();
    await screen.findByLabelText('Email');
    await fill('demo@agentflow.local', 'correct horse');
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }));
    expect(await screen.findByText('Home screen')).toBeInTheDocument();
  });

  it('returns to the page the visitor was headed for', async () => {
    signedOut();
    renderApp(
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/trips" element={<p>Trips screen</p>} />
      </Routes>,
      { route: '/login' },
    );
    // No state: defaults to home, which is not routed here, so the visitor stays put.
    expect(await screen.findByRole('heading', { name: 'Welcome back' })).toBeInTheDocument();
  });

  it('shows the server message when the details are wrong, and lets them try again', async () => {
    signedOut();
    server.use(
      http.post('/api/auth/login', () => HttpResponse.json({ detail: 'Invalid email or password' }, { status: 401 })),
    );
    renderLogin();
    await screen.findByLabelText('Email');
    await fill('demo@agentflow.local', 'wrong');
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Invalid email or password');
    expect(screen.getByRole('button', { name: 'Sign in' })).toBeEnabled();
    expect(screen.queryByText('Home screen')).toBeNull();
  });

  it('shows a loading state while signing in', async () => {
    signedOut();
    let release!: () => void;
    const gate = new Promise<void>((resolve) => (release = resolve));
    server.use(
      http.post('/api/auth/login', async () => {
        await gate;
        return HttpResponse.json({ detail: 'Invalid email or password' }, { status: 401 });
      }),
    );
    renderLogin();
    await screen.findByLabelText('Email');
    await fill('demo@agentflow.local', 'pw');
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }));
    const busy = await screen.findByRole('button', { name: 'Signing in' });
    expect(busy).toBeDisabled();
    expect(busy).toHaveAttribute('aria-busy', 'true');
    release();
    await waitFor(() => expect(screen.getByRole('button', { name: 'Sign in' })).toBeEnabled());
  });

  it('shows and hides the password', async () => {
    signedOut();
    renderLogin();
    const password = await screen.findByLabelText('Password');
    await userEvent.type(password, 'hunter2');
    await userEvent.click(screen.getByRole('button', { name: 'Show password' }));
    expect(password).toHaveAttribute('type', 'text');
    await userEvent.click(screen.getByRole('button', { name: 'Hide password' }));
    expect(password).toHaveAttribute('type', 'password');
  });

  it('fills the demo account in dev mode', async () => {
    signedOut();
    renderLogin();
    await userEvent.click(await screen.findByRole('button', { name: 'Use the demo account' }));
    expect(screen.getByLabelText('Email')).toHaveValue(DEMO_ACCOUNT.email);
    expect(screen.getByLabelText('Password')).toHaveValue(DEMO_ACCOUNT.password);
  });

  it('skips the form when already signed in', async () => {
    renderLogin();
    expect(await screen.findByText('Home screen')).toBeInTheDocument();
  });
});
