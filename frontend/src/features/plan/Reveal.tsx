import { useEffect, useRef, useState, type CSSProperties, type ReactNode, type Ref } from 'react';

import { cn } from '@/lib/cn';

interface RevealProps {
  children: ReactNode;
  /** Position in a staggered group; each step waits 40 ms longer. */
  index?: number;
  /** Extra delay in ms, on top of the stagger. */
  delay?: number;
  className?: string;
  as?: 'div' | 'section' | 'li';
  style?: CSSProperties;
}

/**
 * Fade and rise into place the first time the element scrolls into view.
 *
 * Plain CSS transitions driven by one IntersectionObserver, so there is no
 * animation library cost per card. Where IntersectionObserver is missing
 * (old browsers, jsdom) the content is simply shown, and with
 * `prefers-reduced-motion` the `motion-reduce` classes pin it in place.
 */
export function Reveal({ children, index = 0, delay = 0, className, as = 'div', style }: RevealProps) {
  const ref = useRef<HTMLElement | null>(null);
  const supported = typeof IntersectionObserver !== 'undefined';
  const [shown, setShown] = useState(!supported);

  useEffect(() => {
    const node = ref.current;
    if (shown || !node || !supported) return;
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setShown(true);
          observer.disconnect();
        }
      },
      { rootMargin: '0px 0px -8% 0px', threshold: 0.08 },
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, [shown, supported]);

  const Tag = as as 'div';
  return (
    <Tag
      ref={ref as Ref<HTMLDivElement>}
      className={cn(
        'transition-[opacity,transform] duration-500 ease-soft',
        'motion-reduce:translate-y-0 motion-reduce:opacity-100 motion-reduce:transition-none',
        shown ? 'translate-y-0 opacity-100' : 'translate-y-3 opacity-0',
        className,
      )}
      style={{ transitionDelay: shown ? `${delay + index * 40}ms` : '0ms', ...style }}
    >
      {children}
    </Tag>
  );
}
