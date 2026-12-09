import { Plane } from 'lucide-react';
import { animate, useReducedMotion } from 'motion/react';
import { useEffect, useLayoutEffect, useRef } from 'react';

import { cn } from '@/lib/cn';

export interface RouteLineProps {
  /** Origin code or short name ("DEL"). */
  from: string;
  to: string;
  /** "2h 35m". */
  duration?: string;
  /** 0 reads "Non-stop". */
  stops?: number;
  fromLabel?: string;
  toLabel?: string;
  /** Fly the plane along the path on a loop. Static under reduced motion. */
  animated?: boolean;
  size?: 'md' | 'lg';
  className?: string;
}

// The path is a quadratic curve in a 100 x 32 box stretched to the available width.
const H = 32;
const Y0 = 24;
const CY = -8;

const yAt = (t: number) => (1 - t) * (1 - t) * Y0 + 2 * (1 - t) * t * CY + t * t * Y0;
const slopeAt = (t: number) => 2 * (1 - t) * (CY - Y0) + 2 * t * (Y0 - CY);

function stopsText(stops?: number): string | null {
  if (stops === undefined) return null;
  return stops === 0 ? 'Non-stop' : `${stops} ${stops === 1 ? 'stop' : 'stops'}`;
}

/**
 * Origin, a dotted arc with a plane, destination. Duration and stops sit under the arc.
 * The plane can fly the arc on a loop (`animated`); under reduced motion it rests at the top.
 */
export function RouteLine({
  from,
  to,
  duration,
  stops,
  fromLabel,
  toLabel,
  animated = false,
  size = 'md',
  className,
}: RouteLineProps) {
  const reduce = useReducedMotion();
  const lineRef = useRef<HTMLDivElement>(null);
  const planeRef = useRef<HTMLSpanElement>(null);

  const tRef = useRef(0.5);
  const place = (t: number) => {
    tRef.current = t;
    const el = planeRef.current;
    const width = lineRef.current?.clientWidth ?? 0;
    if (!el) return;
    const angle = (Math.atan2(slopeAt(t), width || 1) * 180) / Math.PI;
    el.style.transform = `translate(${t * width}px, ${yAt(t)}px) translate(-50%, -50%) rotate(${angle + 45}deg)`;
  };

  // Rest position, before first paint.
  useLayoutEffect(() => {
    place(0.5);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps -- `place` only reads refs

  useEffect(() => {
    if (typeof ResizeObserver === 'undefined' || !lineRef.current) return;
    const resize = new ResizeObserver(() => place(tRef.current));
    resize.observe(lineRef.current);
    return () => resize.disconnect();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps -- `place` only reads refs

  useEffect(() => {
    if (!animated || reduce) {
      place(0.5);
      return;
    }
    const controls = animate(0, 1, {
      duration: 3.6,
      ease: [0.45, 0, 0.35, 1],
      repeat: Infinity,
      repeatDelay: 0.7,
      onUpdate: place,
    });
    return () => controls.stop();
  }, [animated, reduce]); // eslint-disable-line react-hooks/exhaustive-deps -- `place` only reads refs

  const meta = [duration, stopsText(stops)].filter(Boolean).join('  ·  ');
  const code = cn('font-display tabular font-medium leading-none text-fg', size === 'lg' ? 'text-5xl' : 'text-3xl');

  return (
    <div
      className={cn('grid w-full grid-cols-[auto_minmax(3.5rem,1fr)_auto] items-center gap-x-3 gap-y-1.5', className)}
      role="group"
      aria-label={`${fromLabel ?? from} to ${toLabel ?? to}${duration ? `, ${duration}` : ''}${stops !== undefined ? `, ${stopsText(stops)}` : ''}`}
    >
      <div className={code}>{from}</div>

      <div ref={lineRef} className="relative" style={{ height: H }} aria-hidden>
        <svg
          viewBox={`0 0 100 ${H}`}
          preserveAspectRatio="none"
          className="absolute inset-0 h-full w-full overflow-visible"
        >
          <path
            d={`M0 ${Y0} Q50 ${CY} 100 ${Y0}`}
            fill="none"
            stroke="rgb(var(--fg-3))"
            strokeOpacity="0.8"
            strokeWidth="2.2"
            strokeLinecap="round"
            strokeDasharray="0.1 7"
            vectorEffect="non-scaling-stroke"
          />
        </svg>
        <span className="absolute left-0 h-2 w-2 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-fg-3 bg-surface" style={{ top: Y0 }} />
        <span className="absolute right-0 h-2 w-2 translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-brand bg-brand" style={{ top: Y0 }} />
        <span ref={planeRef} className="absolute left-0 top-0 text-brand will-change-transform">
          <Plane className="h-[18px] w-[18px] fill-current" strokeWidth={1.5} />
        </span>
      </div>

      <div className={cn(code, 'text-right')}>{to}</div>

      <div className="text-[13px] leading-4 text-fg-3">{fromLabel}</div>
      <div className="whitespace-pre text-center font-mono text-2xs uppercase tracking-wider text-fg-3">{meta}</div>
      <div className="text-right text-[13px] leading-4 text-fg-3">{toLabel}</div>
    </div>
  );
}
