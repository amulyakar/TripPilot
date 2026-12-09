import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { buildTripView } from '../results/model/tripView';
import { buildScenario } from '../results/devFixtures';
import { alternativesFor, pendingTrip } from '../results/reviewFixtures';
import { BookDialog } from './BookDialog';
import { ChangeFlightDialog } from './ChangeFlightDialog';
import { ChangeHotelDialog } from './ChangeHotelDialog';
import { RegenerateDialog } from './RegenerateDialog';
import { ReviewBar, type ReviewBarProps } from './ReviewBar';

vi.setConfig({ testTimeout: 20_000 });

function bar(over: Partial<ReviewBarProps> = {}) {
  const handlers = {
    onChangeFlight: vi.fn(),
    onChangeHotel: vi.fn(),
    onRegenerate: vi.fn(),
    onBook: vi.fn(),
  };
  render(
    <ReviewBar
      state="pending"
      canChangeFlight
      canChangeHotel
      canBook
      canRegenerate
      {...handlers}
      {...over}
    />,
  );
  return handlers;
}

describe('ReviewBar', () => {
  it('says plainly that nothing is booked, and offers the four actions', () => {
    bar();
    const region = screen.getByRole('region', { name: 'Review before booking' });
    expect(within(region).getByTestId('review-message')).toHaveTextContent(
      'Nothing is booked yet. Look it over, change what you like, then book.',
    );
    for (const name of ['Change flight', 'Change hotel', 'Regenerate itinerary', 'Book this trip']) {
      expect(within(region).getByRole('button', { name })).toBeEnabled();
    }
  });

  it('each button calls its own handler', async () => {
    const h = bar();
    await userEvent.click(screen.getByRole('button', { name: 'Change flight' }));
    await userEvent.click(screen.getByRole('button', { name: 'Change hotel' }));
    await userEvent.click(screen.getByRole('button', { name: 'Regenerate itinerary' }));
    await userEvent.click(screen.getByRole('button', { name: 'Book this trip' }));
    expect(h.onChangeFlight).toHaveBeenCalledTimes(1);
    expect(h.onChangeHotel).toHaveBeenCalledTimes(1);
    expect(h.onRegenerate).toHaveBeenCalledTimes(1);
    expect(h.onBook).toHaveBeenCalledTimes(1);
  });

  it('rests the change buttons when there is nothing else to choose, and leaves the others alone', () => {
    bar({ canChangeFlight: false, canChangeHotel: false });
    expect(screen.getByRole('button', { name: 'Change flight' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Change hotel' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Regenerate itinerary' })).toBeEnabled();
    expect(screen.getByRole('button', { name: 'Book this trip' })).toBeEnabled();
  });

  it('disables Book and says why when the server will not take the booking', () => {
    bar({ canBook: false, blockedReason: 'Nothing was booked: the plan is over budget by INR 1,200.' });
    const book = screen.getByRole('button', { name: 'Book this trip' });
    expect(book).toBeDisabled();
    expect(screen.getByTestId('review-blocked')).toHaveTextContent('over budget by INR 1,200');
    expect(book).toHaveAccessibleDescription(/over budget by INR 1,200/);
    // Changing the plan is exactly how to fix that.
    expect(screen.getByRole('button', { name: 'Change hotel' })).toBeEnabled();
  });

  it('leaves out Regenerate when the page cannot start a new run', () => {
    bar({ canRegenerate: false });
    expect(screen.queryByRole('button', { name: 'Regenerate itinerary' })).not.toBeInTheDocument();
  });

  it('while the booking runs, says so and rests every button', () => {
    bar({ state: 'booking' });
    expect(screen.getByTestId('review-message')).toHaveTextContent('Booking your trip.');
    expect(screen.getByRole('status')).toBeInTheDocument();
    for (const name of ['Change flight', 'Change hotel', 'Regenerate itinerary']) {
      expect(screen.getByRole('button', { name })).toBeDisabled();
    }
    expect(screen.getByRole('button', { name: /^Booking$/ })).toBeDisabled();
    expect(screen.queryByRole('button', { name: 'Book this trip' })).not.toBeInTheDocument();
  });

  it('rests everything while a change or a regenerate goes through', () => {
    bar({ busy: true });
    for (const name of ['Change flight', 'Change hotel', 'Regenerate itinerary', 'Book this trip']) {
      expect(screen.getByRole('button', { name })).toBeDisabled();
    }
  });
});

describe('ChangeFlightDialog', () => {
  const alternatives = alternativesFor();

  function open(onChoose = vi.fn().mockResolvedValue(undefined), onOpenChange = vi.fn()) {
    render(<ChangeFlightDialog open onOpenChange={onOpenChange} alternatives={alternatives} onChoose={onChoose} />);
    return { onChoose, onOpenChange };
  }

  it('lists the outbound flights with airline, times, duration, stops and the total price', () => {
    open();
    const dialog = screen.getByRole('dialog', { name: 'Change flight' });
    const rows = within(dialog).getAllByTestId('flight-option');
    expect(rows).toHaveLength(alternatives.flights.outbound.options.length);
    const first = rows[0];
    expect(first).toHaveTextContent('17:10 → 19:45');
    expect(first).toHaveTextContent('IndiGo');
    expect(first).toHaveTextContent('6E 2150');
    expect(first).toHaveTextContent('2h 35m');
    expect(first).toHaveTextContent('Non-stop');
    expect(first).toHaveTextContent('₹19,530');
    expect(first).toHaveTextContent('for 2 travellers, ₹9,765 each');
  });

  it('marks the current flight, and shows each other one against it with a budget marker', () => {
    open();
    const rows = screen.getAllByTestId('flight-option');
    const current = rows.find((r) => r.getAttribute('data-selected') === 'true')!;
    expect(current).toHaveAttribute('aria-current', 'true');
    expect(within(current).getByText('Current')).toBeInTheDocument();
    expect(within(current).getByText('Your current choice')).toBeInTheDocument();
    expect(within(current).queryByRole('button')).not.toBeInTheDocument();

    const dearer = rows.find((r) => r.textContent?.includes('Air India') && r.textContent?.includes('AI 2509'))!;
    expect(within(dearer).getByText('₹2,574 more')).toBeInTheDocument();
    expect(within(dearer).getByText('Fits your budget')).toBeInTheDocument();
    expect(within(dearer).getByRole('button', { name: /^Choose Air India AI 2509/ })).toBeInTheDocument();
  });

  it('shows a flight that would break the budget as over budget, by how much', () => {
    const tight = alternativesFor({ outbound: 0, inbound: 0, hotel: 3 });
    render(<ChangeFlightDialog open onOpenChange={() => {}} alternatives={tight} onChoose={vi.fn()} />);
    const over = screen.getAllByTestId('over-budget');
    expect(over.length).toBeGreaterThan(0);
    expect(over[0]).toHaveTextContent(/^Over budget by ₹/);
  });

  it('choosing a flight sends the right id for its direction, then closes', async () => {
    const { onChoose, onOpenChange } = open();
    const target = alternatives.flights.outbound.options.find((o) => o.airline === 'Air India')!;
    await userEvent.click(screen.getByRole('button', { name: new RegExp(`^Choose Air India ${target.flight_number}`) }));
    expect(onChoose).toHaveBeenCalledTimes(1);
    expect(onChoose.mock.calls[0][0]).toEqual({ outbound_id: target.id });
    await waitFor(() => expect(onOpenChange).toHaveBeenCalledWith(false));
  });

  it('switches to the return flights and sends inbound_id', async () => {
    const { onChoose } = open();
    await userEvent.click(screen.getByRole('radio', { name: 'Return' }));
    expect(screen.getByRole('list', { name: 'Return flights' })).toBeInTheDocument();
    const target = alternatives.flights.inbound.options.find((o) => !o.selected)!;
    await userEvent.click(
      screen.getByRole('button', { name: new RegExp(`^Choose ${target.airline} ${target.flight_number}`) }),
    );
    expect(onChoose.mock.calls[0][0]).toEqual({ inbound_id: target.id });
  });

  it('stays open and says so in plain words when the change does not go through', async () => {
    const onChoose = vi.fn().mockRejectedValue(new Error('The trip is already booked.'));
    const { onOpenChange } = open(onChoose);
    await userEvent.click(screen.getAllByRole('button', { name: /^Choose / })[0]);
    expect(await screen.findByRole('alert')).toHaveTextContent('The trip is already booked.');
    expect(onOpenChange).not.toHaveBeenCalledWith(false);
    expect(screen.getAllByRole('button', { name: /^Choose / })[0]).toBeEnabled();
  });

  it('cannot be double-pressed: the choices rest while one goes through', async () => {
    let finish: () => void = () => {};
    const onChoose = vi.fn(() => new Promise<void>((resolve) => (finish = resolve)));
    open(onChoose);
    const buttons = screen.getAllByRole('button', { name: /^Choose / });
    await userEvent.click(buttons[0]);
    for (const b of screen.getAllByRole('button', { name: /^Choose / })) expect(b).toBeDisabled();
    await userEvent.click(buttons[1]);
    expect(onChoose).toHaveBeenCalledTimes(1);
    await act(async () => finish());
  });

  it('has no direction switch when only one direction has a choice', () => {
    const one = alternativesFor();
    const trimmed = {
      ...one,
      flights: { ...one.flights, inbound: { ...one.flights.inbound, options: one.flights.inbound.options.slice(0, 1) } },
    };
    render(<ChangeFlightDialog open onOpenChange={() => {}} alternatives={trimmed} onChoose={vi.fn()} />);
    expect(screen.queryByRole('radiogroup', { name: 'Which flight' })).not.toBeInTheDocument();
    expect(screen.getByRole('list', { name: 'Outbound flights' })).toBeInTheDocument();
  });
});

describe('ChangeHotelDialog', () => {
  const alternatives = alternativesFor();

  it('lists each hotel with stars or rating, the price for the stay, the difference and the budget marker', () => {
    render(<ChangeHotelDialog open onOpenChange={() => {}} alternatives={alternatives} onChoose={vi.fn()} />);
    const rows = screen.getAllByTestId('hotel-option');
    expect(rows).toHaveLength(alternatives.hotels.options.length);

    const current = rows[0];
    expect(current).toHaveAttribute('aria-current', 'true');
    expect(current).toHaveTextContent('Baga Beachway, GuestHouse');
    expect(current).toHaveTextContent('Your current choice');
    expect(current).toHaveTextContent('₹7,165');
    expect(current).toHaveTextContent('4 nights, ₹1,791 a night');

    const asta = rows.find((r) => r.textContent?.includes('Asta by Avim'))!;
    expect(within(asta).getByRole('img', { name: '4 stars' })).toBeInTheDocument();
    expect(asta).toHaveTextContent('8.8/10 guests');
    expect(asta).toHaveTextContent('₹23,271 more');
    expect(within(asta).getByTestId('over-budget')).toHaveTextContent('Over budget by ₹10,039');
    expect(within(rows[1]).getByTestId('fits-budget')).toBeInTheDocument();
  });

  it('choosing a hotel sends hotel_id, then closes', async () => {
    const onChoose = vi.fn().mockResolvedValue(undefined);
    const onOpenChange = vi.fn();
    render(<ChangeHotelDialog open onOpenChange={onOpenChange} alternatives={alternatives} onChoose={onChoose} />);
    const vistar = alternatives.hotels.options.find((o) => o.name === 'Vistar Holidays')!;
    await userEvent.click(screen.getByRole('button', { name: 'Choose Vistar Holidays' }));
    expect(onChoose).toHaveBeenCalledTimes(1);
    expect(onChoose.mock.calls[0][0]).toEqual({ hotel_id: vistar.id });
    await waitFor(() => expect(onOpenChange).toHaveBeenCalledWith(false));
  });

  it('shows a refusal inline and stays open', async () => {
    const onChoose = vi.fn().mockRejectedValue(new Error('Booking is already in progress.'));
    render(<ChangeHotelDialog open onOpenChange={() => {}} alternatives={alternatives} onChoose={onChoose} />);
    await userEvent.click(screen.getByRole('button', { name: 'Choose Vistar Holidays' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Booking is already in progress.');
  });
});

describe('BookDialog', () => {
  function view() {
    const { workflow, tasks, alternatives } = pendingTrip();
    return buildTripView(workflow, tasks, alternatives ?? null);
  }

  it('states exactly what will be booked, the total, and that it is a sandbox test', () => {
    render(<BookDialog open onOpenChange={() => {}} view={view()} onConfirm={vi.fn()} />);
    const dialog = screen.getByRole('dialog', { name: 'Book this trip?' });
    const summary = within(dialog).getByTestId('book-summary');
    expect(summary).toHaveTextContent('Out: IndiGo 6E 2150, DEL → GOI');
    expect(summary).toHaveTextContent('Back: IndiGo 6E 5008, GOI → DEL');
    expect(summary).toHaveTextContent('₹39,604 for 2 travellers');
    expect(summary).toHaveTextContent('Baga Beachway, GuestHouse');
    expect(summary).toHaveTextContent('4 nights, ₹7,165 for the stay');
    expect(within(dialog).getByTestId('book-total')).toHaveTextContent('₹46,769');
    expect(within(dialog).getByTestId('book-total')).toHaveTextContent('of your ₹60,000 budget');
    expect(within(dialog).getByText('This is a sandbox test booking, no money moves.')).toBeInTheDocument();
  });

  it('confirms, and a double click books once', async () => {
    let finish: () => void = () => {};
    const onConfirm = vi.fn(() => new Promise<void>((resolve) => (finish = resolve)));
    const onOpenChange = vi.fn();
    render(<BookDialog open onOpenChange={onOpenChange} view={view()} onConfirm={onConfirm} />);
    const confirm = screen.getByRole('button', { name: 'Confirm booking' });
    await userEvent.dblClick(confirm);
    expect(onConfirm).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('button', { name: 'Booking' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Not yet' })).toBeDisabled();
    await act(async () => finish());
    await waitFor(() => expect(onOpenChange).toHaveBeenCalledWith(false));
    expect(onConfirm).toHaveBeenCalledTimes(1);
  });

  it('shows the server\'s sentence inline when it will not book, and offers another try', async () => {
    const onConfirm = vi
      .fn()
      .mockRejectedValueOnce(new Error('Nothing was booked: the plan is over budget by INR 1,200.'))
      .mockResolvedValueOnce(undefined);
    const onOpenChange = vi.fn();
    render(<BookDialog open onOpenChange={onOpenChange} view={view()} onConfirm={onConfirm} />);
    await userEvent.click(screen.getByRole('button', { name: 'Confirm booking' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Nothing was booked: the plan is over budget by INR 1,200.');
    expect(onOpenChange).not.toHaveBeenCalledWith(false);
    await userEvent.click(screen.getByRole('button', { name: 'Confirm booking' }));
    await waitFor(() => expect(onOpenChange).toHaveBeenCalledWith(false));
    expect(onConfirm).toHaveBeenCalledTimes(2);
  });

  it('"Not yet" closes without booking', async () => {
    const onConfirm = vi.fn();
    const onOpenChange = vi.fn();
    render(<BookDialog open onOpenChange={onOpenChange} view={view()} onConfirm={onConfirm} />);
    await userEvent.click(screen.getByRole('button', { name: 'Not yet' }));
    expect(onOpenChange).toHaveBeenCalledWith(false);
    expect(onConfirm).not.toHaveBeenCalled();
  });

  it('copes with a plan that has no hotel', () => {
    const { workflow, tasks, alternatives } = buildScenario('no-hotel') as ReturnType<typeof pendingTrip>;
    const v = buildTripView(workflow, tasks, alternatives ?? null);
    render(<BookDialog open onOpenChange={() => {}} view={v} onConfirm={vi.fn()} />);
    expect(screen.queryByText('Hotel')).not.toBeInTheDocument();
    expect(screen.getByText('Flights')).toBeInTheDocument();
  });
});

describe('RegenerateDialog', () => {
  it('is a small, calm confirm that plans the same request again', async () => {
    const onConfirm = vi.fn();
    const onOpenChange = vi.fn();
    render(<RegenerateDialog open onOpenChange={onOpenChange} onConfirm={onConfirm} />);
    const dialog = screen.getByRole('dialog', { name: 'Plan this trip again?' });
    expect(dialog).toHaveTextContent('same request and the same travel style');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Plan it again' }));
    expect(onConfirm).toHaveBeenCalledTimes(1);
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });

  it('"Keep this plan" does nothing but close', async () => {
    const onConfirm = vi.fn();
    const onOpenChange = vi.fn();
    render(<RegenerateDialog open onOpenChange={onOpenChange} onConfirm={onConfirm} />);
    await userEvent.click(screen.getByRole('button', { name: 'Keep this plan' }));
    expect(onConfirm).not.toHaveBeenCalled();
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });
});
