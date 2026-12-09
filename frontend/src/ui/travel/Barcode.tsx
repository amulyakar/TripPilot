import { useMemo } from 'react';

import { cn } from '@/lib/cn';

export interface BarcodeProps {
  /** The seed: the same value always draws the same bars. */
  value: string;
  className?: string;
}

function seedFrom(text: string): number {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

function mulberry32(seed: number) {
  let a = seed;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** Deterministic bar layout: [x, width] pairs plus the total width. Exported for tests. */
export function barLayout(value: string): { bars: Array<[number, number]>; width: number } {
  const rand = mulberry32(seedFrom(value || 'trippilot'));
  const widths = [1, 1, 1, 2, 2, 3];
  const gaps = [1, 1, 2, 2, 3];
  const bars: Array<[number, number]> = [];
  let x = 0;
  const push = (w: number, gap: number) => {
    bars.push([x, w]);
    x += w + gap;
  };
  // Guard pattern at the start, like a real symbology.
  push(2, 1);
  push(1, 2);
  for (let i = 0; i < 46; i++) {
    push(widths[Math.floor(rand() * widths.length)], gaps[Math.floor(rand() * gaps.length)]);
  }
  push(1, 2);
  push(2, 0);
  return { bars, width: x };
}

/** A decorative barcode. It carries no data and is hidden from assistive technology. */
export function Barcode({ value, className }: BarcodeProps) {
  const { bars, width } = useMemo(() => barLayout(value), [value]);
  return (
    <svg
      aria-hidden
      viewBox={`0 0 ${width} 40`}
      preserveAspectRatio="none"
      className={cn('block h-10 w-full max-w-[220px] text-fg/80', className)}
      fill="currentColor"
      shapeRendering="crispEdges"
    >
      {bars.map(([x, w], i) => (
        <rect key={i} x={x} y={0} width={w} height={40} />
      ))}
    </svg>
  );
}
