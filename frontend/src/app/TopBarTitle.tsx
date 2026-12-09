import { createContext, useContext, useEffect, type ReactNode } from 'react';
import { createPortal } from 'react-dom';

interface TitleSlot {
  el: HTMLElement | null;
  register: (delta: number) => void;
}

export const TitleSlotContext = createContext<TitleSlot | null>(null);

/**
 * Put something in the top bar's title slot (for example "Delhi to Goa" on a trip page).
 * It replaces the default section name while mounted. Renders nothing outside the app shell.
 */
export function TopBarTitle({ children }: { children: ReactNode }) {
  const slot = useContext(TitleSlotContext);
  const register = slot?.register;
  useEffect(() => {
    register?.(1);
    return () => register?.(-1);
  }, [register]);
  if (!slot?.el) return null;
  return createPortal(children, slot.el);
}
