import type { FieldKey } from './tripForm';

/** What to focus inside each field's wrapper (`data-plan-field`). */
const TARGETS: Record<FieldKey | 'text', string> = {
  origin: 'input',
  destination: 'input',
  dates: 'button',
  travellers: 'button',
  budget: 'input',
  text: 'textarea',
};

/** Move focus to a field and bring it into view; used after a submit that found a problem. */
export function focusField(form: HTMLFormElement | null, field: FieldKey | 'text'): void {
  const target = form?.querySelector<HTMLElement>(`[data-plan-field="${field}"] ${TARGETS[field]}`);
  if (!target) return;
  target.focus({ preventScroll: true });
  target.scrollIntoView?.({ block: 'center', behavior: 'smooth' });
}
