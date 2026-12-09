import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Plane } from 'lucide-react';
import { createRef } from 'react';
import { describe, expect, it, vi } from 'vitest';

import { Button } from './Button';

describe('Button', () => {
  it('is a real button that defaults to type=button', async () => {
    const onClick = vi.fn();
    render(<Button onClick={onClick}>Plan my trip</Button>);
    const button = screen.getByRole('button', { name: 'Plan my trip' });
    expect(button).toHaveAttribute('type', 'button');
    await userEvent.click(button);
    expect(onClick).toHaveBeenCalledTimes(1);
  });

  it('applies variants and merges className so the caller wins', () => {
    render(
      <Button variant="primary" size="lg" className="w-full px-2">
        Go
      </Button>,
    );
    const button = screen.getByRole('button', { name: 'Go' });
    expect(button).toHaveClass('bg-brand-gradient', 'w-full', 'px-2');
    expect(button).not.toHaveClass('px-7');
  });

  it('forwards a ref', () => {
    const ref = createRef<HTMLButtonElement>();
    render(<Button ref={ref}>Ref</Button>);
    expect(ref.current).toBeInstanceOf(HTMLButtonElement);
  });

  it('shows loading: busy, disabled, a spinner, and no click', async () => {
    const onClick = vi.fn();
    render(
      <Button loading onClick={onClick}>
        Planning
      </Button>,
    );
    const button = screen.getByRole('button', { name: 'Planning' });
    expect(button).toBeDisabled();
    expect(button).toHaveAttribute('aria-busy', 'true');
    expect(button.querySelector('svg.animate-spin')).not.toBeNull();
    await userEvent.click(button);
    expect(onClick).not.toHaveBeenCalled();
  });

  it('does not fire when disabled', async () => {
    const onClick = vi.fn();
    render(
      <Button disabled onClick={onClick}>
        Nope
      </Button>,
    );
    await userEvent.click(screen.getByRole('button', { name: 'Nope' }));
    expect(onClick).not.toHaveBeenCalled();
  });

  it('accepts icons as a component or an element', () => {
    render(
      <Button leftIcon={Plane} rightIcon={<span data-testid="right" />}>
        Icons
      </Button>,
    );
    const button = screen.getByRole('button', { name: 'Icons' });
    expect(button.querySelector('svg')).not.toBeNull();
    expect(screen.getByTestId('right')).toBeInTheDocument();
  });

  it('renders the child element with asChild, keeping the link semantics', () => {
    render(
      <Button asChild variant="outline" leftIcon={Plane}>
        <a href="/trips">My trips</a>
      </Button>,
    );
    const link = screen.getByRole('link', { name: 'My trips' });
    expect(link).toHaveAttribute('href', '/trips');
    expect(link).toHaveClass('border');
    expect(link.querySelector('svg')).not.toBeNull();
    expect(screen.queryByRole('button')).toBeNull();
  });
});
