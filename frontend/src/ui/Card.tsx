import { cva, type VariantProps } from 'class-variance-authority';
import { forwardRef, type HTMLAttributes } from 'react';

import { cn } from '@/lib/cn';

const cardVariants = cva('relative rounded-lg border text-fg', {
  variants: {
    variant: {
      default: 'border-line/15 bg-surface shadow-card',
      // Glass is for overlays and hero surfaces only.
      glass: 'glass border-line/20 shadow-pop',
      flat: 'border-line/10 bg-surface-2/60',
      brand: 'border-brand/30 bg-surface shadow-card [background-image:linear-gradient(135deg,rgb(var(--brand)/0.14),rgb(var(--brand-2)/0.05))]',
    },
    interactive: {
      true: 'cursor-pointer transition-[transform,box-shadow,border-color] duration-200 ease-soft hover:-translate-y-0.5 hover:border-line/30 hover:shadow-pop focus-visible:-translate-y-0.5 active:translate-y-0',
      false: '',
    },
  },
  defaultVariants: { variant: 'default', interactive: false },
});

export interface CardProps
  extends HTMLAttributes<HTMLDivElement>,
    Omit<VariantProps<typeof cardVariants>, 'interactive'> {
  interactive?: boolean;
}

export const Card = forwardRef<HTMLDivElement, CardProps>(function Card(
  { className, variant, interactive = false, ...props },
  ref,
) {
  return <div ref={ref} className={cn(cardVariants({ variant, interactive }), className)} {...props} />;
});

export const CardHeader = forwardRef<HTMLDivElement, HTMLAttributes<HTMLDivElement>>(
  function CardHeader({ className, ...props }, ref) {
    return <div ref={ref} className={cn('flex flex-col gap-1.5 p-5 pb-3', className)} {...props} />;
  },
);

export const CardTitle = forwardRef<HTMLHeadingElement, HTMLAttributes<HTMLHeadingElement>>(
  function CardTitle({ className, children, ...props }, ref) {
    return (
      <h3
        ref={ref}
        className={cn('font-display text-xl font-medium leading-tight tracking-tight text-fg', className)}
        {...props}
      >
        {children}
      </h3>
    );
  },
);

export const CardDescription = forwardRef<HTMLParagraphElement, HTMLAttributes<HTMLParagraphElement>>(
  function CardDescription({ className, ...props }, ref) {
    return <p ref={ref} className={cn('text-[13px] leading-5 text-fg-3', className)} {...props} />;
  },
);

export const CardContent = forwardRef<HTMLDivElement, HTMLAttributes<HTMLDivElement>>(
  function CardContent({ className, ...props }, ref) {
    return <div ref={ref} className={cn('p-5 pt-2', className)} {...props} />;
  },
);

export const CardFooter = forwardRef<HTMLDivElement, HTMLAttributes<HTMLDivElement>>(
  function CardFooter({ className, ...props }, ref) {
    return <div ref={ref} className={cn('flex items-center gap-3 p-5 pt-2', className)} {...props} />;
  },
);
