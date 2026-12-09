import type { CSSProperties } from 'react';
import { Toaster as Sonner, toast } from 'sonner';

import { useTheme } from './brand/useTheme';

/** Themed toasts. Mount once (AppProviders does). Use `toast.success('...')` anywhere. */
export function Toaster() {
  const { resolved } = useTheme();
  return (
    <Sonner
      theme={resolved}
      position="bottom-right"
      offset={{ bottom: 16, right: 16 }}
      mobileOffset={{ bottom: 88, left: 16, right: 16 }}
      gap={10}
      // Inline custom properties beat the library's own theme rules.
      style={
        {
          '--normal-bg': 'rgb(var(--surface-2))',
          '--normal-text': 'rgb(var(--fg))',
          '--normal-border': 'rgb(var(--line) / 0.25)',
        } as CSSProperties
      }
      toastOptions={{
        classNames: {
          toast: 'font-sans text-sm',
          title: 'font-medium',
          description: '!text-fg-2',
        },
      }}
    />
  );
}

export { toast };
