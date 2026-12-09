import { cva, type VariantProps } from 'class-variance-authority';
import { Children, cloneElement, forwardRef, isValidElement, type ButtonHTMLAttributes, type ReactElement, type ReactNode, type Ref } from 'react';

import { cn } from '@/lib/cn';

import { renderIcon, type IconProp } from './icon';
import { Slot } from './slot';
import { Spinner } from './Spinner';

export const buttonVariants = cva(
  [
    'relative inline-flex select-none items-center justify-center gap-2 whitespace-nowrap font-medium',
    'transition-[background-color,border-color,color,box-shadow,transform,opacity,filter] duration-200 ease-soft',
    'active:scale-[0.98] disabled:pointer-events-none disabled:opacity-50 aria-busy:cursor-progress',
    '[&_svg]:shrink-0',
  ],
  {
    variants: {
      variant: {
        // One per view. Brand gradient, brand-ink text, a glow that arrives on hover.
        primary:
          'bg-brand-gradient font-semibold text-brand-ink shadow-inset hover:shadow-glow hover:brightness-105',
        secondary:
          'border border-line/15 bg-surface-2 text-fg hover:border-line/30 hover:bg-surface-3',
        outline: 'border border-line/25 bg-transparent text-fg hover:border-line/40 hover:bg-surface-2',
        ghost: 'bg-transparent text-fg-2 hover:bg-surface-2 hover:text-fg',
        danger: 'bg-danger font-semibold text-brand-ink hover:brightness-110',
        link: 'h-auto min-h-0 rounded-sm p-0 text-brand underline-offset-4 hover:underline active:scale-100',
      },
      size: {
        // sm is 36px tall but keeps a 44px touch target through the pseudo-element.
        sm: "h-9 rounded-md px-3 text-[13px] before:absolute before:inset-x-0 before:-inset-y-1 before:content-['']",
        md: 'h-11 rounded-md px-5 text-sm',
        lg: 'h-12 rounded-lg px-7 text-base',
        icon: 'h-11 w-11 rounded-md p-0',
      },
    },
    defaultVariants: { variant: 'secondary', size: 'md' },
  },
);

export interface ButtonProps
  extends ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {
  loading?: boolean;
  leftIcon?: IconProp;
  rightIcon?: IconProp;
  /** Render the single child element (a Link, an anchor) with the button's look. */
  asChild?: boolean;
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  {
    className,
    variant,
    size,
    loading = false,
    leftIcon,
    rightIcon,
    asChild = false,
    disabled,
    children,
    type,
    ...props
  },
  ref,
) {
  const classes = cn(buttonVariants({ variant, size }), className);

  const iconClass = size === 'lg' ? 'h-5 w-5' : 'h-4 w-4';

  if (asChild && isValidElement(children)) {
    // The icons go inside the child (the link), around its own content.
    const child = children as ReactElement<{ children?: ReactNode }>;
    const inner =
      leftIcon || rightIcon
        ? cloneElement(
            child,
            undefined,
            renderIcon(leftIcon, iconClass),
            ...Children.toArray(child.props.children),
            renderIcon(rightIcon, iconClass),
          )
        : child;
    return (
      <Slot ref={ref as Ref<HTMLElement>} className={classes} {...props}>
        {inner}
      </Slot>
    );
  }

  return (
    <button
      ref={ref}
      type={type ?? 'button'}
      className={classes}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      {...props}
    >
      {loading ? <Spinner size="sm" aria-hidden /> : renderIcon(leftIcon, iconClass)}
      {children}
      {!loading && renderIcon(rightIcon, iconClass)}
    </button>
  );
});
