import { cloneElement, isValidElement, type ComponentType, type ReactElement, type ReactNode } from 'react';

import { cn } from '@/lib/cn';

/**
 * Anywhere an icon is accepted you can pass either an element (`<Plane />`) or a
 * component (`Plane`, e.g. a lucide icon). Strings and numbers render as text.
 */
export type IconProp = ReactNode | ComponentType<{ className?: string }>;

const FORWARD_REF = Symbol.for('react.forward_ref');
const MEMO = Symbol.for('react.memo');

function isComponentType(value: unknown): value is ComponentType<{ className?: string }> {
  if (typeof value === 'function') return true;
  if (value && typeof value === 'object' && '$$typeof' in value) {
    const tag = (value as { $$typeof: symbol }).$$typeof;
    return tag === FORWARD_REF || tag === MEMO;
  }
  return false;
}

/** Render an `IconProp` with a class applied. Decorative icons are hidden from screen readers. */
export function renderIcon(icon: IconProp, className?: string): ReactNode {
  if (icon === null || icon === undefined || icon === false || icon === true) return null;
  if (isValidElement(icon)) {
    const el = icon as ReactElement<{ className?: string }>;
    return cloneElement(el, { className: cn(className, el.props.className) });
  }
  if (isComponentType(icon)) {
    const Icon = icon as ComponentType<{ className?: string; 'aria-hidden'?: boolean }>;
    return <Icon className={className} aria-hidden />;
  }
  return icon as ReactNode;
}
