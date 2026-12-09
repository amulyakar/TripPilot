import { useMemo, type CSSProperties, type HTMLAttributes, type ReactNode } from 'react';

import { cn } from '@/lib/cn';

export type DestinationMood =
  | 'coast'
  | 'heritage'
  | 'forest'
  | 'neon'
  | 'sunset'
  | 'alpine'
  | 'desert'
  | 'dusk';

export interface DestinationArtProps extends Omit<HTMLAttributes<HTMLDivElement>, 'children'> {
  city: string;
  /** Interests steer the mood: beach to coast, history to heritage, nature to forest, nightlife to neon. */
  interests?: string[];
  className?: string;
  /** Rendered on top of the art, in white. */
  children?: ReactNode;
}

function hash(text: string): number {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

/** FNV leaves weak low bits; a final avalanche spreads cities across all eight moods. */
function mix(h: number): number {
  let x = h ^ (h >>> 16);
  x = Math.imul(x, 0x7feb352d);
  x ^= x >>> 15;
  x = Math.imul(x, 0x846ca68b);
  x ^= x >>> 16;
  return x >>> 0;
}

function rng(seed: number) {
  let a = seed;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

interface Palette {
  /** Gradient from top-left to bottom-right. Every stop is dark enough for white text. */
  base: [string, string];
  /** Soft light pools: colour, alpha (kept low so text contrast holds). */
  glows: Array<[string, number]>;
  /** Sun, moon, lit windows. */
  accent: string;
}

/**
 * Eight curated palettes. Each is tuned so white text keeps at least 4.5:1 at the brightest
 * point it can reach (the lightest base stop with both glows stacked at full strength).
 * Use `text-white`; translucent white (`text-white/80`) is not covered.
 */
const PALETTES: Record<DestinationMood, Palette> = {
  coast: { base: ['#08334a', '#0d6073'], glows: [['#2dd4bf', 0.2], ['#7db6ff', 0.15]], accent: '#ffe2b0' },
  heritage: { base: ['#451a10', '#7d3519'], glows: [['#ffb36b', 0.28], ['#ff7a59', 0.19]], accent: '#ffd9a0' },
  forest: { base: ['#0b2c22', '#1b5a3d'], glows: [['#5eead4', 0.17], ['#a3e635', 0.16]], accent: '#d9f99d' },
  neon: { base: ['#1b0b3d', '#48186a'], glows: [['#f472b6', 0.34], ['#22d3ee', 0.26]], accent: '#67e8f9' },
  sunset: { base: ['#451530', '#9a3438'], glows: [['#ffb05b', 0.24], ['#fb7185', 0.16]], accent: '#ffd27a' },
  alpine: { base: ['#10264a', '#2a4c86'], glows: [['#bcd7ff', 0.2], ['#7db6ff', 0.19]], accent: '#e6f0ff' },
  desert: { base: ['#412410', '#854e1a'], glows: [['#ffd27a', 0.16], ['#ff9a59', 0.11]], accent: '#ffe3a6' },
  dusk: { base: ['#1c1a4a', '#552878'], glows: [['#fda4af', 0.3], ['#a78bfa', 0.28]], accent: '#fecdd3' },
};

export const DESTINATION_MOODS = Object.keys(PALETTES) as DestinationMood[];

const MOOD_BY_INTEREST: Array<[RegExp, DestinationMood]> = [
  [/beach|coast|sea|island/i, 'coast'],
  [/histor|heritage|museum|temple|fort|culture/i, 'heritage'],
  [/nature|forest|hik|wildlife|adventure|trek/i, 'forest'],
  [/nightlife|club|party|bar/i, 'neon'],
];

/** The mood for a city: from interests when one matches, else a stable hash of the name. */
export function moodForCity(city: string, interests: string[] = []): DestinationMood {
  for (const interest of interests) {
    for (const [pattern, mood] of MOOD_BY_INTEREST) {
      if (pattern.test(interest)) return mood;
    }
  }
  return DESTINATION_MOODS[mix(hash(city.trim().toLowerCase())) % DESTINATION_MOODS.length];
}

/* ------------------------------------------------------------------ */
/* Silhouettes, drawn into a 400 x 240 box anchored to the bottom      */
/* ------------------------------------------------------------------ */

const DARK = '#05070f';

function Waves() {
  const wave = (y: number, o: number, shift: number) => (
    <path
      key={y}
      d={`M${-60 + shift} ${y} Q${-10 + shift} ${y - 14} ${40 + shift} ${y} T${140 + shift} ${y} T${240 + shift} ${y} T${340 + shift} ${y} T${440 + shift} ${y} V240 H-60Z`}
      fill={DARK}
      opacity={o}
    />
  );
  return (
    <>
      {wave(182, 0.14, 0)}
      {wave(200, 0.2, 30)}
      {wave(218, 0.3, -20)}
    </>
  );
}

function Heritage() {
  return (
    <>
      <path
        d="M0 240V212h34v-34h6v-16h4v16h6v34h26v-30c0-24 16-42 32-42s32 18 32 42v30h26v-22h6v-14h4v14h6v22h28v-46h6l9-18 9 18h6v46h22v-24q0-12 10-12t10 12v24h38v-38l7-14 7 14v38h28v-30h6v-16h4v16h6v30h28v28Z"
        fill={DARK}
        opacity="0.32"
      />
      <path d="M0 240v-12h400v12Z" fill={DARK} opacity="0.35" />
    </>
  );
}

function Pines({ seed }: { seed: number }) {
  const r = rng(seed);
  const pine = (x: number, base: number, h: number) =>
    `M${x} ${base - h}L${x + h * 0.3} ${base - h * 0.4}L${x + h * 0.15} ${base - h * 0.4}L${x + h * 0.38} ${base}L${x - h * 0.38} ${base}L${x - h * 0.15} ${base - h * 0.4}L${x - h * 0.3} ${base - h * 0.4}Z`;
  const row = (base: number, count: number, minH: number, maxH: number, o: number) => {
    let d = '';
    for (let i = 0; i < count; i++) {
      d += pine((i + r() * 0.6) * (440 / count) - 20, base, minH + r() * (maxH - minH));
    }
    return <path key={base} d={d} fill={DARK} opacity={o} />;
  };
  return (
    <>
      {row(200, 11, 50, 90, 0.22)}
      {row(232, 9, 60, 110, 0.34)}
    </>
  );
}

function Skyline({ seed, lit }: { seed: number; lit: string }) {
  const r = rng(seed);
  const blocks: Array<{ x: number; w: number; h: number }> = [];
  let x = -6;
  while (x < 410) {
    const w = 18 + Math.floor(r() * 26);
    blocks.push({ x, w, h: 40 + Math.floor(r() * 110) });
    x += w + 2;
  }
  return (
    <>
      {blocks.map((b, i) => (
        <rect key={i} x={b.x} y={240 - b.h} width={b.w} height={b.h} fill={DARK} opacity="0.4" />
      ))}
      {blocks.map((b, i) =>
        Array.from({ length: Math.floor(b.h / 22) }, (_, row) =>
          r() > 0.55 ? (
            <rect key={`${i}-${row}`} x={b.x + 4 + Math.floor(r() * (b.w - 12))} y={240 - b.h + 8 + row * 18} width="3" height="3" fill={lit} opacity="0.65" />
          ) : null,
        ),
      )}
    </>
  );
}

function Hills({ accent }: { accent: string }) {
  return (
    <>
      <circle cx="290" cy="150" r="62" fill={accent} opacity="0.14" />
      <circle cx="290" cy="150" r="38" fill={accent} opacity="0.85" />
      <path d="M0 240V176Q70 150 150 176T300 168T400 180V240Z" fill={DARK} opacity="0.22" />
      <path d="M0 240V204Q90 178 180 204T400 198V240Z" fill={DARK} opacity="0.34" />
    </>
  );
}

function Peaks() {
  return (
    <>
      <path d="M0 240L66 128L108 176L170 86L242 192L304 118L362 182L400 150V240Z" fill={DARK} opacity="0.28" />
      <path d="M170 86L150 118l14-6 10 14 10-16 14 8z" fill="#fff" opacity="0.2" />
      <path d="M66 128L52 150l10-4 8 10 8-10z" fill="#fff" opacity="0.16" />
      <path d="M0 240L40 190L96 222L170 176L250 228L330 184L400 214V240Z" fill={DARK} opacity="0.36" />
    </>
  );
}

function Dunes({ accent }: { accent: string }) {
  return (
    <>
      <circle cx="318" cy="92" r="44" fill={accent} opacity="0.14" />
      <circle cx="318" cy="92" r="22" fill={accent} opacity="0.85" />
      <path d="M0 240V196Q80 150 170 190T330 176T400 196V240Z" fill={DARK} opacity="0.22" />
      <path d="M0 240V214Q100 176 200 214T400 208V240Z" fill={DARK} opacity="0.34" />
    </>
  );
}

function Dusk({ seed, accent }: { seed: number; accent: string }) {
  const r = rng(seed);
  return (
    <>
      <circle cx="318" cy="70" r="20" fill={accent} opacity="0.8" />
      {Array.from({ length: 16 }, (_, i) => (
        <circle key={i} cx={r() * 400} cy={8 + r() * 100} r={0.8 + r() * 1.1} fill="#fff" opacity={0.35 + r() * 0.4} />
      ))}
      <Skyline seed={seed + 7} lit={accent} />
    </>
  );
}

function Silhouette({ mood, seed, accent }: { mood: DestinationMood; seed: number; accent: string }) {
  switch (mood) {
    case 'coast':
      return (
        <>
          <circle cx="306" cy="112" r="46" fill={accent} opacity="0.14" />
          <circle cx="306" cy="112" r="26" fill={accent} opacity="0.85" />
          <Waves />
        </>
      );
    case 'heritage':
      return <Heritage />;
    case 'forest':
      return <Pines seed={seed} />;
    case 'neon':
      return <Skyline seed={seed} lit={accent} />;
    case 'sunset':
      return <Hills accent={accent} />;
    case 'alpine':
      return <Peaks />;
    case 'desert':
      return <Dunes accent={accent} />;
    case 'dusk':
      return <Dusk seed={seed} accent={accent} />;
  }
}

/**
 * Generative cover art for a city: layered gradients, a silhouette, paper grain and the city
 * name as a giant serif watermark. Pure CSS and SVG, deterministic, no network images.
 * Overlay white text in `children`. Give it a width (it is an inline-size container: the watermark scales with it); height is free.
 */
export function DestinationArt({ city, interests, className, children, style, ...props }: DestinationArtProps) {
  const art = useMemo(() => {
    const mood = moodForCity(city, interests);
    const palette = PALETTES[mood];
    const seed = hash(city.trim().toLowerCase());
    const r = rng(seed);
    const glow = (colour: string, alpha: number, x: number, y: number, size: number) =>
      `radial-gradient(${size}% ${size * 1.2}% at ${x}% ${y}%, ${colour}${Math.round(alpha * 255)
        .toString(16)
        .padStart(2, '0')}, transparent 70%)`;
    const background = [
      'linear-gradient(to top, rgb(0 0 0 / 0.32), transparent 55%)',
      glow(palette.glows[0][0], palette.glows[0][1], 8 + r() * 40, 4 + r() * 30, 70),
      glow(palette.glows[1][0], palette.glows[1][1], 55 + r() * 40, 5 + r() * 40, 60),
      `linear-gradient(135deg, ${palette.base[0]}, ${palette.base[1]})`,
    ].join(', ');
    const name = city.trim() || 'Somewhere';
    // Fit the name to roughly the card width, in container-query units.
    const fontSize = Math.max(14, Math.min(42, 112 / (Math.max(name.length, 4) * 0.56)));
    return { mood, palette, seed, background, name, fontSize };
  }, [city, interests]);

  return (
    <div
      data-mood={art.mood}
      className={cn('grain relative isolate overflow-hidden text-white', className)}
      style={{ backgroundImage: art.background, containerType: 'inline-size', ...style } as CSSProperties}
      {...props}
    >
      <svg
        aria-hidden
        viewBox="0 0 400 240"
        preserveAspectRatio="xMidYMax slice"
        className="pointer-events-none absolute inset-0 h-full w-full"
      >
        <Silhouette mood={art.mood} seed={art.seed} accent={art.palette.accent} />
      </svg>
      <span
        aria-hidden
        className="pointer-events-none absolute right-[-0.03em] top-[-0.1em] select-none whitespace-nowrap font-display font-semibold leading-none tracking-tighter text-white/[0.11]"
        style={{ fontSize: `${art.fontSize}cqw`, fontVariationSettings: "'SOFT' 100, 'opsz' 144" }}
      >
        {art.name}
      </span>
      <div className="relative z-10 h-full">{children}</div>
    </div>
  );
}
