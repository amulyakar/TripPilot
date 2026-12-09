import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';

import { Field } from './Field';
import { Input, Textarea } from './Input';

describe('Field', () => {
  it('labels the control and wires nothing extra when there is no message', () => {
    render(
      <Field label="Email">
        <Input type="email" />
      </Field>,
    );
    const input = screen.getByLabelText('Email');
    expect(input.tagName).toBe('INPUT');
    expect(input).not.toHaveAttribute('aria-describedby');
    expect(input).not.toHaveAttribute('aria-invalid');
  });

  it('describes the control with the hint', () => {
    render(
      <Field label="From" hint="A city or an airport code.">
        <Input />
      </Field>,
    );
    const input = screen.getByLabelText('From');
    const hint = screen.getByText('A city or an airport code.');
    expect(input).toHaveAttribute('aria-describedby', hint.id);
  });

  it('marks the control invalid and points at the error first, then the hint', () => {
    render(
      <Field label="Email" hint="We never share it." error="Enter a valid email.">
        <Input />
      </Field>,
    );
    const input = screen.getByLabelText('Email');
    expect(input).toHaveAttribute('aria-invalid', 'true');
    const error = screen.getByText('Enter a valid email.');
    const hint = screen.getByText('We never share it.');
    const ids = input.getAttribute('aria-describedby')!.split(' ');
    expect(ids[0]).toBe(error.closest('p')!.id);
    expect(ids).toContain(hint.id);
  });

  it('announces errors politely', () => {
    const { container } = render(
      <Field label="Name" error="Tell us what to call you.">
        <Input />
      </Field>,
    );
    expect(container.querySelector('[aria-live="polite"]')).toHaveTextContent('Tell us what to call you.');
  });

  it('works with a textarea and an explicit id', () => {
    render(
      <Field label="Notes" htmlFor="notes-field">
        <Textarea id="notes-field" />
      </Field>,
    );
    expect(screen.getByLabelText('Notes')).toHaveAttribute('id', 'notes-field');
  });

  it('can hide the label visually but keep it for screen readers', () => {
    render(
      <Field label="Search" hideLabel>
        <Input />
      </Field>,
    );
    expect(screen.getByText('Search')).toHaveClass('sr-only');
    expect(screen.getByLabelText('Search')).toBeInTheDocument();
  });

  it('lets people type', async () => {
    render(
      <Field label="From">
        <Input />
      </Field>,
    );
    const input = screen.getByLabelText('From');
    await userEvent.type(input, 'Delhi');
    expect(input).toHaveValue('Delhi');
  });
});
