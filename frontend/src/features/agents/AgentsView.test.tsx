import { act, renderHook, screen, within } from '@testing-library/react';
import { http, HttpResponse } from 'msw';
import { useReducedMotion } from 'motion/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { renderApp } from '@/test/utils';
import { server } from '@/test/server';

import { AgentsView } from './AgentsView';
import { PipelineDiagram } from './PipelineDiagram';
import { STEPS } from './pipeline';
import { ProvidersStrip } from './ProvidersStrip';
import { useRevealOnce } from './useRevealOnce';

// motion reads the reduced-motion preference once per page load, so tests switch it through a mock.
vi.mock('motion/react', async (importOriginal) => {
  const actual = await importOriginal<typeof import('motion/react')>();
  return { ...actual, useReducedMotion: vi.fn(() => false) };
});

const READY = {
  status: 'ready',
  mongodb: true,
  providers: { serpapi: true, duffel: false, liteapi: true, geoapify: true },
  sandbox_only: true,
  auto_book: true,
  booking_available: false,
};

describe('PipelineDiagram', () => {
  it('draws all eight steps, in plan order, each with what it reads and returns', () => {
    renderApp(<PipelineDiagram />, { withAuth: false });

    const names = STEPS.map((s) => `Step ${s.number}: ${s.name}`);
    for (const name of names) {
      const card = screen.getByRole('article', { name });
      expect(within(card).getByText('Reads')).toBeInTheDocument();
      expect(within(card).getByText('Returns')).toBeInTheDocument();
    }
    expect(screen.getAllByRole('article')).toHaveLength(8);

    // DOM order is step order, so a screen reader hears intake to response.
    const order = screen.getAllByRole('article').map((el) => el.getAttribute('data-step'));
    expect(order).toEqual(['intake', 'flights', 'hotels', 'places', 'itinerary', 'booking', 'verification', 'response']);
  });

  it('marks the three searches as parallel and booking as never retried', () => {
    renderApp(<PipelineDiagram />, { withAuth: false });
    expect(screen.getAllByText(/steps 2, 3 and 4 run at the same time/i).length).toBeGreaterThan(0);
    const booking = screen.getByRole('article', { name: 'Step 6: Booking' });
    expect(within(booking).getByText(/no retries/i)).toBeInTheDocument();
    expect(within(booking).getByText('Optional')).toBeInTheDocument();
    expect(within(screen.getByRole('article', { name: 'Step 1: Intake' })).getByText('Critical')).toBeInTheDocument();
  });

  it('is revealed straight away when the browser cannot observe scrolling', () => {
    renderApp(<PipelineDiagram />, { withAuth: false });
    expect(screen.getByTestId('pipeline')).toHaveAttribute('data-revealed', 'true');
  });

  it('waits to be scrolled into view, then stays revealed (plays once)', () => {
    let callback: IntersectionObserverCallback = () => {};
    const disconnect = vi.fn();
    class FakeObserver {
      constructor(cb: IntersectionObserverCallback) {
        callback = cb;
      }
      observe() {}
      unobserve() {}
      disconnect = disconnect;
    }
    vi.stubGlobal('IntersectionObserver', FakeObserver);

    renderApp(<PipelineDiagram />, { withAuth: false });
    expect(screen.getByTestId('pipeline')).toHaveAttribute('data-revealed', 'false');

    act(() => callback([{ isIntersecting: true } as IntersectionObserverEntry], {} as IntersectionObserver));
    expect(screen.getByTestId('pipeline')).toHaveAttribute('data-revealed', 'true');
    expect(disconnect).toHaveBeenCalled();

    // Scrolling away and back does nothing: the entrance is one time only.
    act(() => callback([{ isIntersecting: false } as IntersectionObserverEntry], {} as IntersectionObserver));
    expect(screen.getByTestId('pipeline')).toHaveAttribute('data-revealed', 'true');
    vi.unstubAllGlobals();
  });
});

describe('useRevealOnce with reduced motion', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.mocked(useReducedMotion).mockReturnValue(false);
  });

  it('reveals immediately without observing anything', () => {
    const observe = vi.fn();
    class Spy {
      observe = observe;
      unobserve() {}
      disconnect() {}
    }
    vi.stubGlobal('IntersectionObserver', Spy);
    vi.mocked(useReducedMotion).mockReturnValue(true);

    const { result } = renderHook(() => useRevealOnce<HTMLDivElement>());
    expect(result.current[1]).toBe(true);
    expect(observe).not.toHaveBeenCalled();
  });
});

describe('ProvidersStrip', () => {
  it('names the five providers and shows live key status from /health/ready', async () => {
    server.use(http.get('/health/ready', () => HttpResponse.json(READY)));
    renderApp(<ProvidersStrip />, { withAuth: false });

    expect(screen.getByRole('heading', { name: /google flights, via serpapi/i })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Duffel' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'LiteAPI' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Geoapify' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Open-Meteo' })).toBeInTheDocument();

    const duffel = await screen.findByText('Not set up');
    expect(duffel.closest('li')).toHaveAttribute('data-provider', 'duffel');
    expect(screen.getAllByText('Set up')).toHaveLength(3);
    expect(screen.getByText('No key needed')).toBeInTheDocument();
  });

  it('still explains the providers when the status call fails', async () => {
    server.use(http.get('/health/ready', () => HttpResponse.json({ detail: 'down' }, { status: 500 })));
    renderApp(<ProvidersStrip />, { withAuth: false });

    expect(await screen.findByText(/live provider status is not available/i)).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Duffel' })).toBeInTheDocument();
    expect(screen.queryByText('Set up')).not.toBeInTheDocument();
  });
});

describe('AgentsView', () => {
  it('has the pipeline, partners and safety sections and nothing about models, tokens or agents', async () => {
    server.use(http.get('/health/ready', () => HttpResponse.json(READY)));
    renderApp(<AgentsView />, { withAuth: false });

    expect(screen.getByRole('heading', { name: /eight steps, in a fixed order/i })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: /what each provider does/i })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: /why a bad booking cannot happen/i })).toBeInTheDocument();

    // The four guarantees.
    expect(screen.getByRole('heading', { name: /sandbox lock, in four places/i })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: /one booking per leg, enforced by the database/i })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: /budget gate/i })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: /checked by code/i })).toBeInTheDocument();

    await screen.findAllByText('Set up');
    const text = document.body.textContent ?? '';
    expect(text).not.toMatch(/\b(tokens?|models?|llm|circuit|notional|agents?)\b/i);
  });
});
