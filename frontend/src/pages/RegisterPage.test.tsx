import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { Route, Routes } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';

import { server } from '@/test/server';
import { renderApp } from '@/test/utils';

import RegisterPage, { passwordStrength } from './RegisterPage';

const signedOut = () =>
  server.use(http.post('/api/auth/refresh', () => HttpResponse.json({ detail: 'none' }, { status: 401 })));

function renderRegister() {
  return renderApp(
    <Routes>
      <Route path="/register" element={<RegisterPage />} />
      <Route path="/" element={<p>Home screen</p>} />
    </Routes>,
    { route: '/register' },
  );
}

describe('passwordStrength', () => {
  it('is empty with no input, and says how many characters are missing', () => {
    expect(passwordStrength('').score).toBe(0);
    expect(passwordStrength('abc')).toMatchObject({ score: 1, label: 'Too short' });
    expect(passwordStrength('abc').hint).toBe('5 more characters to go.');
    expect(passwordStrength('abcdefg').hint).toBe('1 more character to go.');
  });

  it('flags a common password and grades the rest', () => {
    expect(passwordStrength('Password123')).toMatchObject({ score: 1, label: 'Too common' });
    expect(passwordStrength('plainlowercase').score).toBeLessThan(4);
    expect(passwordStrength('Tr1p-Pilot-2026!')).toMatchObject({ score: 4, label: 'Strong' });
  });
});

describe('RegisterPage', () => {
  it('renders the form', async () => {
    signedOut();
    renderRegister();
    expect(await screen.findByRole('heading', { name: 'Create your account' })).toBeInTheDocument();
    for (const label of ['Name', 'Email', 'Password']) expect(screen.getByLabelText(label)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Sign in' })).toHaveAttribute('href', '/login');
  });

  it('asks for what is missing, kindly', async () => {
    signedOut();
    renderRegister();
    await userEvent.click(await screen.findByRole('button', { name: 'Create account' }));
    expect(await screen.findByText('Tell us what to call you.')).toBeInTheDocument();
    expect(screen.getByText('Enter a valid email address.')).toBeInTheDocument();
    expect(screen.getByText('Use at least 8 characters.')).toBeInTheDocument();
  });

  it('updates the strength hint as the password grows', async () => {
    signedOut();
    renderRegister();
    const password = await screen.findByLabelText('Password');
    await userEvent.type(password, 'abc');
    expect(screen.getByText('Too short.')).toBeInTheDocument();
    await userEvent.clear(password);
    await userEvent.type(password, 'Tr1p-Pilot-2026!');
    expect(screen.getByText('Strong.')).toBeInTheDocument();
  });

  it('creates the account, signs in and goes home', async () => {
    signedOut();
    const body = vi.fn();
    server.use(
      http.post('/api/auth/register', async ({ request }) => {
        body(await request.json());
        return HttpResponse.json({ user_id: 'u9', name: 'Asha Rao', email: 'asha@example.com' }, { status: 201 });
      }),
    );
    renderRegister();
    await userEvent.type(await screen.findByLabelText('Name'), 'Asha Rao');
    await userEvent.type(screen.getByLabelText('Email'), 'asha@example.com');
    await userEvent.type(screen.getByLabelText('Password'), 'Tr1p-Pilot-2026!');
    await userEvent.click(screen.getByRole('button', { name: 'Create account' }));
    expect(await screen.findByText('Home screen')).toBeInTheDocument();
    expect(body).toHaveBeenCalledWith({ name: 'Asha Rao', email: 'asha@example.com', password: 'Tr1p-Pilot-2026!' });
  });

  it('shows the server message for a duplicate email and keeps the form', async () => {
    signedOut();
    server.use(http.post('/api/auth/register', () => HttpResponse.json({ detail: 'That email is already registered' }, { status: 409 })));
    renderRegister();
    await userEvent.type(await screen.findByLabelText('Name'), 'Asha');
    await userEvent.type(screen.getByLabelText('Email'), 'asha@example.com');
    await userEvent.type(screen.getByLabelText('Password'), 'Tr1p-Pilot-2026!');
    await userEvent.click(screen.getByRole('button', { name: 'Create account' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('That email is already registered');
    expect(screen.getByLabelText('Name')).toHaveValue('Asha');
    expect(screen.getByRole('button', { name: 'Create account' })).toBeEnabled();
  });

  it('shows the weak-password message from the server', async () => {
    signedOut();
    server.use(
      http.post('/api/auth/register', () =>
        HttpResponse.json({ detail: 'Password is too common' }, { status: 400 }),
      ),
    );
    renderRegister();
    await userEvent.type(await screen.findByLabelText('Name'), 'Asha');
    await userEvent.type(screen.getByLabelText('Email'), 'asha@example.com');
    await userEvent.type(screen.getByLabelText('Password'), 'longenough1');
    await userEvent.click(screen.getByRole('button', { name: 'Create account' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Password is too common');
  });
});
