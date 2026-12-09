import {
  cloneElement,
  forwardRef,
  isValidElement,
  type CSSProperties,
  type HTMLAttributes,
  type MutableRefObject,
  type ReactElement,
  type ReactNode,
  type Ref,
} from 'react';

import { cn } from '@/lib/cn';

type AnyProps = Record<string, unknown>;

function setRef<T>(ref: Ref<T> | undefined, node: T | null) {
  if (typeof ref === 'function') ref(node);
  else if (ref) (ref as MutableRefObject<T | null>).current = node;
}

function composeRefs<T>(...refs: Array<Ref<T> | undefined>) {
  return (node: T | null) => refs.forEach((ref) => setRef(ref, node));
}

/**
 * A tiny `asChild` slot: renders its single child element with the slot's props
 * merged in (classes joined, handlers chained, refs composed). It is what lets
 * `<Button asChild><Link to="/">...</Link></Button>` render one anchor.
 */
export const Slot = forwardRef<HTMLElement, HTMLAttributes<HTMLElement> & { children?: ReactNode }>(
  function Slot({ children, ...slotProps }, forwardedRef) {
    if (!isValidElement(children)) return null;
    const child = children as ReactElement<AnyProps>;
    const childProps = child.props;
    const merged: AnyProps = { ...(slotProps as AnyProps), ...childProps };

    for (const key of Object.keys(slotProps)) {
      const slotValue = (slotProps as AnyProps)[key];
      const childValue = childProps[key];
      if (/^on[A-Z]/.test(key) && typeof slotValue === 'function' && typeof childValue === 'function') {
        merged[key] = (...args: unknown[]) => {
          (childValue as (...a: unknown[]) => void)(...args);
          (slotValue as (...a: unknown[]) => void)(...args);
        };
      }
    }
    merged.className = cn(
      (slotProps as AnyProps).className as string | undefined,
      childProps.className as string | undefined,
    );
    merged.style = {
      ...((slotProps as AnyProps).style as CSSProperties | undefined),
      ...(childProps.style as CSSProperties | undefined),
    };
    // React 19 passes `ref` as a normal prop.
    merged.ref = composeRefs(forwardedRef, childProps.ref as Ref<HTMLElement> | undefined);
    return cloneElement(child, merged);
  },
);
