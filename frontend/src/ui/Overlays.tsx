import * as RD from '@radix-ui/react-dialog';
import * as RDM from '@radix-ui/react-dropdown-menu';
import * as RP from '@radix-ui/react-popover';
import * as RT from '@radix-ui/react-tooltip';
import { X } from 'lucide-react';
import {
  forwardRef,
  type ComponentPropsWithoutRef,
  type ElementRef,
  type HTMLAttributes,
  type ReactNode,
} from 'react';

import { cn } from '@/lib/cn';

import { renderIcon, type IconProp } from './icon';

/* ------------------------------------------------------------------ */
/* Dialog                                                              */
/* ------------------------------------------------------------------ */

export const Dialog = RD.Root;
export const DialogTrigger = RD.Trigger;
export const DialogClose = RD.Close;

const DIALOG_SIZES = { sm: 'max-w-sm', md: 'max-w-lg', lg: 'max-w-2xl' } as const;

export interface DialogContentProps extends ComponentPropsWithoutRef<typeof RD.Content> {
  size?: keyof typeof DIALOG_SIZES;
  /** Hide the corner close button (for dialogs that must be answered, like an approval). */
  hideClose?: boolean;
}

export const DialogContent = forwardRef<ElementRef<typeof RD.Content>, DialogContentProps>(
  function DialogContent({ className, children, size = 'md', hideClose, ...props }, ref) {
    return (
      <RD.Portal>
        <RD.Overlay className="tp-overlay fixed inset-0 z-[60] grid place-items-center overflow-y-auto bg-bg/70 p-4 backdrop-blur-sm">
          <RD.Content
            ref={ref}
            className={cn(
              'tp-dialog relative my-auto w-full rounded-xl border border-line/20 bg-surface-2 p-6 text-fg shadow-pop outline-none',
              DIALOG_SIZES[size],
              className,
            )}
            {...props}
          >
            {children}
            {hideClose ? null : (
              <RD.Close
                aria-label="Close"
                className="absolute right-3 top-3 flex h-9 w-9 items-center justify-center rounded-full text-fg-3 transition-colors hover:bg-surface-3 hover:text-fg"
              >
                <X className="h-4 w-4" aria-hidden />
              </RD.Close>
            )}
          </RD.Content>
        </RD.Overlay>
      </RD.Portal>
    );
  },
);

export function DialogHeader({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return <div className={cn('mb-4 flex flex-col gap-1.5 pr-8', className)} {...props} />;
}

export const DialogTitle = forwardRef<ElementRef<typeof RD.Title>, ComponentPropsWithoutRef<typeof RD.Title>>(
  function DialogTitle({ className, ...props }, ref) {
    return (
      <RD.Title
        ref={ref}
        className={cn('font-display text-2xl font-medium leading-tight tracking-tight text-fg', className)}
        {...props}
      />
    );
  },
);

export const DialogDescription = forwardRef<
  ElementRef<typeof RD.Description>,
  ComponentPropsWithoutRef<typeof RD.Description>
>(function DialogDescription({ className, ...props }, ref) {
  return <RD.Description ref={ref} className={cn('text-sm leading-6 text-fg-2', className)} {...props} />;
});

export function DialogFooter({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn('mt-6 flex flex-col-reverse gap-2 sm:flex-row sm:items-center sm:justify-end', className)}
      {...props}
    />
  );
}

/* ------------------------------------------------------------------ */
/* Popover                                                             */
/* ------------------------------------------------------------------ */

export const Popover = RP.Root;
export const PopoverTrigger = RP.Trigger;
export const PopoverAnchor = RP.Anchor;
export const PopoverClose = RP.Close;

export const PopoverContent = forwardRef<ElementRef<typeof RP.Content>, ComponentPropsWithoutRef<typeof RP.Content>>(
  function PopoverContent({ className, align = 'start', sideOffset = 8, collisionPadding = 8, ...props }, ref) {
    return (
      <RP.Portal>
        <RP.Content
          ref={ref}
          align={align}
          sideOffset={sideOffset}
          collisionPadding={collisionPadding}
          className={cn(
            'tp-pop z-[70] max-w-[calc(100vw-1rem)] rounded-lg border border-line/20 bg-surface-2 p-4 text-fg shadow-pop outline-none',
            className,
          )}
          {...props}
        />
      </RP.Portal>
    );
  },
);

/* ------------------------------------------------------------------ */
/* Tooltip                                                             */
/* ------------------------------------------------------------------ */

export function TooltipProvider({ delayDuration = 250, ...props }: ComponentPropsWithoutRef<typeof RT.Provider>) {
  return <RT.Provider delayDuration={delayDuration} skipDelayDuration={300} {...props} />;
}

export interface TooltipProps {
  content: ReactNode;
  children: ReactNode;
  side?: 'top' | 'right' | 'bottom' | 'left';
  className?: string;
}

/** Wraps a single focusable child. Works without an outer provider (it brings its own). */
export function Tooltip({ content, children, side = 'top', className }: TooltipProps) {
  if (content === null || content === undefined || content === false || content === '') {
    return <>{children}</>;
  }
  return (
    <RT.Provider delayDuration={250} skipDelayDuration={300}>
      <RT.Root>
        <RT.Trigger asChild>{children}</RT.Trigger>
        <RT.Portal>
          <RT.Content
            side={side}
            sideOffset={8}
            collisionPadding={8}
            className={cn(
              'tp-pop z-[80] max-w-xs rounded-md border border-line/20 bg-surface-3 px-2.5 py-1.5 text-[13px] leading-5 text-fg shadow-pop',
              className,
            )}
          >
            {content}
          </RT.Content>
        </RT.Portal>
      </RT.Root>
    </RT.Provider>
  );
}

/* ------------------------------------------------------------------ */
/* Dropdown menu                                                       */
/* ------------------------------------------------------------------ */

export const DropdownMenu = RDM.Root;
export const DropdownMenuTrigger = RDM.Trigger;
export const DropdownMenuGroup = RDM.Group;

export const DropdownMenuContent = forwardRef<
  ElementRef<typeof RDM.Content>,
  ComponentPropsWithoutRef<typeof RDM.Content>
>(function DropdownMenuContent({ className, sideOffset = 8, align = 'end', collisionPadding = 8, ...props }, ref) {
  return (
    <RDM.Portal>
      <RDM.Content
        ref={ref}
        sideOffset={sideOffset}
        align={align}
        collisionPadding={collisionPadding}
        className={cn(
          'tp-pop z-[70] min-w-[12rem] rounded-lg border border-line/20 bg-surface-2 p-1.5 text-fg shadow-pop',
          className,
        )}
        {...props}
      />
    </RDM.Portal>
  );
});

export interface DropdownMenuItemProps extends ComponentPropsWithoutRef<typeof RDM.Item> {
  icon?: IconProp;
  destructive?: boolean;
}

export const DropdownMenuItem = forwardRef<ElementRef<typeof RDM.Item>, DropdownMenuItemProps>(
  function DropdownMenuItem({ className, icon, destructive, children, ...props }, ref) {
    return (
      <RDM.Item
        ref={ref}
        className={cn(
          'relative flex min-h-10 cursor-pointer select-none items-center gap-2.5 rounded-md px-3 py-2 text-sm outline-none',
          'text-fg-2 transition-colors data-[highlighted]:bg-surface-3 data-[highlighted]:text-fg',
          'data-[disabled]:pointer-events-none data-[disabled]:opacity-40',
          destructive && 'text-danger data-[highlighted]:text-danger',
          className,
        )}
        {...props}
      >
        {icon ? renderIcon(icon, 'h-4 w-4 shrink-0') : null}
        {children}
      </RDM.Item>
    );
  },
);

export const DropdownMenuLabel = forwardRef<
  ElementRef<typeof RDM.Label>,
  ComponentPropsWithoutRef<typeof RDM.Label>
>(function DropdownMenuLabel({ className, ...props }, ref) {
  return <RDM.Label ref={ref} className={cn('px-3 py-2 text-[13px] text-fg-3', className)} {...props} />;
});

export const DropdownMenuSeparator = forwardRef<
  ElementRef<typeof RDM.Separator>,
  ComponentPropsWithoutRef<typeof RDM.Separator>
>(function DropdownMenuSeparator({ className, ...props }, ref) {
  return <RDM.Separator ref={ref} className={cn('-mx-1.5 my-1.5 h-px bg-line/15', className)} {...props} />;
});
