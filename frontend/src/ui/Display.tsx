import { cva, type VariantProps } from 'class-variance-authority';
import { AlertTriangle, Compass, KeyRound, ServerCrash, WifiOff } from 'lucide-react';
import { motion, useReducedMotion } from 'motion/react';
import { forwardRef, useState, type HTMLAttributes, type ReactNode } from 'react';

import { errorMessage } from '@/api/client';
import { cn } from '@/lib/cn';
import { initials } from '@/lib/format';

import { Button } from './Button';
import { renderIcon, type IconProp } from './icon';

/* ------------------------------------------------------------------ */
/* Badge                                                               */
/* ------------------------------------------------------------------ */

export type BadgeTone = 'neutral' | 'brand' | 'success' | 'warning' | 'danger' | 'info' | 'violet';
export type BadgeVariant = 'soft' | 'solid' | 'outline';

/** Class sets per tone and variant, spelled out so Tailwind can see every class. */
const TONE_CLASSES: Record<BadgeTone, Record<BadgeVariant, string>> = {
  neutral: {
    soft: 'bg-fg/10 text-fg-2',
    solid: 'bg-fg text-bg',
    outline: 'border-line/30 text-fg-2',
  },
  brand: {
    soft: 'bg-brand/15 text-brand',
    solid: 'bg-brand text-brand-ink',
    outline: 'border-brand/50 text-brand',
  },
  success: {
    soft: 'bg-success/15 text-success',
    solid: 'bg-success text-brand-ink',
    outline: 'border-success/50 text-success',
  },
  warning: {
    soft: 'bg-warning/15 text-warning',
    solid: 'bg-warning text-brand-ink',
    outline: 'border-warning/50 text-warning',
  },
  danger: {
    soft: 'bg-danger/15 text-danger',
    solid: 'bg-danger text-brand-ink',
    outline: 'border-danger/50 text-danger',
  },
  info: {
    soft: 'bg-sky/15 text-sky',
    solid: 'bg-sky text-brand-ink',
    outline: 'border-sky/50 text-sky',
  },
  violet: {
    soft: 'bg-violet/15 text-violet',
    solid: 'bg-violet text-brand-ink',
    outline: 'border-violet/50 text-violet',
  },
};

const badgeBase =
  'inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border border-transparent px-2.5 py-[3px] text-xs font-medium leading-4';

export interface BadgeProps extends HTMLAttributes<HTMLSpanElement> {
  tone?: BadgeTone;
  variant?: BadgeVariant;
  /** A small status dot before the label. Colour is never the only signal: keep the text. */
  dot?: boolean;
  icon?: IconProp;
}

export const Badge = forwardRef<HTMLSpanElement, BadgeProps>(function Badge(
  { tone = 'neutral', variant = 'soft', dot, icon, className, children, ...props },
  ref,
) {
  return (
    <span ref={ref} className={cn(badgeBase, TONE_CLASSES[tone][variant], className)} {...props}>
      {dot ? <span aria-hidden className="h-1.5 w-1.5 rounded-full bg-current" /> : null}
      {icon ? renderIcon(icon, 'h-3.5 w-3.5') : null}
      {children}
    </span>
  );
});

/* ------------------------------------------------------------------ */
/* Avatar                                                              */
/* ------------------------------------------------------------------ */

const AVATAR_TINTS = [
  'from-[#ff8a5b] to-[#ffc857] text-[#1a0e08]',
  'from-[#2dd4bf] to-[#7db6ff] text-[#06181a]',
  'from-[#a78bfa] to-[#7db6ff] text-[#0f0a22]',
  'from-[#fb7185] to-[#ffc857] text-[#240a10]',
  'from-[#34d399] to-[#2dd4bf] text-[#04170f]',
  'from-[#7db6ff] to-[#a78bfa] text-[#08122a]',
  'from-[#ffc857] to-[#34d399] text-[#1a1203]',
  'from-[#f472b6] to-[#a78bfa] text-[#240a1c]',
] as const;

function hash(text: string): number {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

const AVATAR_SIZES = { xs: 'h-6 w-6 text-[10px]', sm: 'h-8 w-8 text-xs', md: 'h-10 w-10 text-sm', lg: 'h-14 w-14 text-lg' } as const;

export interface AvatarProps extends HTMLAttributes<HTMLSpanElement> {
  name: string;
  src?: string;
  size?: keyof typeof AVATAR_SIZES;
}

/** Image when it loads; otherwise initials on a colour derived from the name. */
export const Avatar = forwardRef<HTMLSpanElement, AvatarProps>(function Avatar(
  { name, src, size = 'md', className, ...props },
  ref,
) {
  const [failed, setFailed] = useState(false);
  const tint = AVATAR_TINTS[hash(name) % AVATAR_TINTS.length];
  return (
    <span
      ref={ref}
      role="img"
      aria-label={name}
      className={cn(
        'relative inline-flex shrink-0 select-none items-center justify-center overflow-hidden rounded-full bg-gradient-to-br font-semibold',
        AVATAR_SIZES[size],
        tint,
        className,
      )}
      {...props}
    >
      {src && !failed ? (
        <img
          src={src}
          alt=""
          className="h-full w-full object-cover"
          onError={() => setFailed(true)}
          width={56}
          height={56}
        />
      ) : (
        <span aria-hidden>{initials(name)}</span>
      )}
    </span>
  );
});

/* ------------------------------------------------------------------ */
/* Progress                                                            */
/* ------------------------------------------------------------------ */

const progressVariants = cva('h-full rounded-full', {
  variants: {
    tone: {
      brand: 'bg-brand-gradient',
      teal: 'bg-teal',
      success: 'bg-success',
      warning: 'bg-warning',
      danger: 'bg-danger',
      info: 'bg-sky',
    },
  },
  defaultVariants: { tone: 'brand' },
});

export interface ProgressProps
  extends Omit<HTMLAttributes<HTMLDivElement>, 'children'>,
    VariantProps<typeof progressVariants> {
  /** 0 to 100. */
  value: number;
  indeterminate?: boolean;
}

export const Progress = forwardRef<HTMLDivElement, ProgressProps>(function Progress(
  { value, tone, indeterminate, className, ...props },
  ref,
) {
  const reduce = useReducedMotion();
  const pct = Math.min(100, Math.max(0, value));
  return (
    <div
      ref={ref}
      role="progressbar"
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={indeterminate ? undefined : Math.round(pct)}
      className={cn('relative h-2 w-full overflow-hidden rounded-full bg-surface-3', className)}
      {...props}
    >
      {indeterminate ? (
        <span className={cn(progressVariants({ tone }), 'tp-indeterminate-bar absolute inset-y-0 left-0 w-2/5')} />
      ) : (
        <motion.div
          className={progressVariants({ tone })}
          initial={false}
          animate={{ width: `${pct}%` }}
          transition={reduce ? { duration: 0 } : { duration: 0.5, ease: [0.22, 1, 0.36, 1] }}
        />
      )}
    </div>
  );
});

/* ------------------------------------------------------------------ */
/* Empty and error states                                              */
/* ------------------------------------------------------------------ */

export interface EmptyStateProps extends Omit<HTMLAttributes<HTMLDivElement>, 'title'> {
  icon: IconProp;
  title: ReactNode;
  description?: ReactNode;
  action?: ReactNode;
}

export function EmptyState({ icon, title, description, action, className, ...props }: EmptyStateProps) {
  return (
    <div
      className={cn(
        'flex flex-col items-center justify-center gap-3 rounded-lg border border-dashed border-line/25 px-6 py-12 text-center',
        className,
      )}
      {...props}
    >
      <span className="flex h-12 w-12 items-center justify-center rounded-full bg-surface-2 text-brand shadow-inset ring-1 ring-line/15">
        {renderIcon(icon, 'h-5 w-5')}
      </span>
      <h3 className="font-display text-xl font-medium text-fg">{title}</h3>
      {description ? <p className="max-w-sm text-sm leading-6 text-fg-2">{description}</p> : null}
      {action ? <div className="mt-1">{action}</div> : null}
    </div>
  );
}

interface FriendlyError {
  icon: IconProp;
  title: string;
  body: string;
}

function describeError(error: unknown): FriendlyError {
  const status = (error as { response?: { status?: number } } | null)?.response?.status;
  const hasResponse = Boolean((error as { response?: unknown } | null)?.response);
  const isAxios = Boolean((error as { isAxiosError?: boolean } | null)?.isAxiosError);

  if (isAxios && !hasResponse) {
    return {
      icon: WifiOff,
      title: 'We cannot reach the server',
      body: 'Check your connection and try again. If you are running this locally, the backend may be down.',
    };
  }
  if (status === 401 || status === 403) {
    return {
      icon: KeyRound,
      title: status === 401 ? 'Please sign in again' : 'That is not available to you',
      body: errorMessage(error, 'Your session may have ended.'),
    };
  }
  if (status === 404) {
    return { icon: Compass, title: 'We could not find that', body: errorMessage(error, 'It may have been removed.') };
  }
  if (status === 429) {
    return { icon: AlertTriangle, title: 'Slow down a moment', body: errorMessage(error) };
  }
  if (status && status >= 500) {
    return {
      icon: ServerCrash,
      title: 'Something broke on our side',
      body: errorMessage(error, 'It is not you. Try again in a moment.'),
    };
  }
  return {
    icon: AlertTriangle,
    title: 'Something went wrong',
    body: errorMessage(error, 'Please try again.'),
  };
}

export interface ErrorStateProps extends HTMLAttributes<HTMLDivElement> {
  error: unknown;
  onRetry?: () => void;
  /** Compact for inline use inside a card. */
  compact?: boolean;
}

/** Friendly copy for any error, with a retry. Never prints a stack or a raw object. */
export function ErrorState({ error, onRetry, compact, className, ...props }: ErrorStateProps) {
  const { icon, title, body } = describeError(error);
  return (
    <div
      role="alert"
      className={cn(
        'flex flex-col items-center justify-center gap-3 rounded-lg border border-danger/25 bg-danger/[0.06] px-6 text-center',
        compact ? 'py-6' : 'py-12',
        className,
      )}
      {...props}
    >
      <span className="flex h-12 w-12 items-center justify-center rounded-full bg-danger/15 text-danger">
        {renderIcon(icon, 'h-5 w-5')}
      </span>
      <h3 className="font-display text-xl font-medium text-fg">{title}</h3>
      <p className="max-w-md text-sm leading-6 text-fg-2">{body}</p>
      {onRetry ? (
        <Button variant="outline" size="sm" onClick={onRetry} className="mt-1">
          Try again
        </Button>
      ) : null}
    </div>
  );
}
