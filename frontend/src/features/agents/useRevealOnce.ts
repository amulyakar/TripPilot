import { useReducedMotion } from 'motion/react';
import { useEffect, useRef, useState, type RefObject } from 'react';

/**
 * True once the element has scrolled into view, and then for good: the
 * pipeline plays its entrance one time, it does not replay on every scroll.
 *
 * Revealed straight away when the visitor prefers reduced motion or the browser
 * has no IntersectionObserver (which also keeps jsdom tests simple), so content
 * is never stuck invisible.
 */
export function useRevealOnce<T extends Element>(
  rootMargin = '0px 0px -12% 0px',
): [RefObject<T | null>, boolean] {
  const ref = useRef<T | null>(null);
  const reduced = useReducedMotion();
  const unsupported = typeof IntersectionObserver === 'undefined';
  const [seen, setSeen] = useState(false);

  useEffect(() => {
    if (seen || reduced || unsupported) return;
    const node = ref.current;
    if (!node) return;
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setSeen(true);
          observer.disconnect();
        }
      },
      { rootMargin, threshold: 0.15 },
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, [seen, reduced, unsupported, rootMargin]);

  return [ref, seen || Boolean(reduced) || unsupported];
}
