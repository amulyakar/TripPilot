import * as RD from '@radix-ui/react-dialog';
import { Command } from 'cmdk';
import { LogOut, Monitor, Moon, Plane, Search, Sun } from 'lucide-react';
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { useNavigate } from 'react-router-dom';

import { useAuth } from '@/auth/AuthContext';
import { planPath } from '@/lib/destinations';
import { setTheme, useTheme } from '@/ui/brand/useTheme';
import { renderIcon, type IconProp } from '@/ui/icon';
import { Kbd } from '@/ui/Misc';

import { navFor } from './nav';

interface PaletteContext {
  open: boolean;
  setOpen: (open: boolean) => void;
}

const Ctx = createContext<PaletteContext | null>(null);

/** Opens and closes the palette from anywhere in the shell. */
export function useCommandPalette(): PaletteContext {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error('useCommandPalette must be used inside CommandPaletteProvider');
  return ctx;
}

export function CommandPaletteProvider({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        setOpen((value) => !value);
      }
    }
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  const value = useMemo(() => ({ open, setOpen }), [open]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

const QUICK_ROUTES: Array<[string, string]> = [
  ['Delhi', 'Goa'],
  ['Mumbai', 'Bengaluru'],
  ['Delhi', 'Jaipur'],
  ['Mumbai', 'Goa'],
];

/** "plan delhi to goa" or just "delhi to goa". */
function parseRouteQuery(query: string): [string, string] | null {
  const match = /^(?:plan\s+)?([a-z][a-z .'-]{1,40}?)\s+to\s+([a-z][a-z .'-]{1,40})$/i.exec(query.trim());
  if (!match) return null;
  const tidy = (s: string) =>
    s
      .trim()
      .replace(/\s+/g, ' ')
      .replace(/\b\w/g, (c) => c.toUpperCase());
  return [tidy(match[1]), tidy(match[2])];
}

const itemClass = [
  'flex min-h-11 cursor-pointer select-none items-center gap-3 rounded-md px-3 py-2 text-sm text-fg-2 outline-none',
  'data-[selected=true]:bg-surface-3 data-[selected=true]:text-fg',
].join(' ');

function Item({
  icon,
  children,
  hint,
  ...props
}: {
  icon: IconProp;
  children: ReactNode;
  hint?: string;
  value: string;
  keywords?: string[];
  onSelect: () => void;
  forceMount?: boolean;
}) {
  return (
    <Command.Item className={itemClass} {...props}>
      <span className="flex h-5 w-5 shrink-0 items-center justify-center text-fg-3">{renderIcon(icon, 'h-4 w-4')}</span>
      <span className="min-w-0 flex-1 truncate">{children}</span>
      {hint ? <span className="font-mono text-2xs uppercase tracking-wider text-fg-3">{hint}</span> : null}
    </Command.Item>
  );
}

/** Ctrl or Cmd + K: jump to a page, start a route, switch the theme, sign out. */
export function CommandPalette() {
  const { open, setOpen } = useCommandPalette();
  const navigate = useNavigate();
  const { user, logout } = useAuth();
  const { theme } = useTheme();
  const [query, setQuery] = useState('');

  useEffect(() => {
    if (!open) setQuery('');
  }, [open]);

  const run = useCallback(
    (action: () => void) => () => {
      setOpen(false);
      action();
    },
    [setOpen],
  );

  const typedRoute = parseRouteQuery(query);
  const groupHeading =
    '[&_[cmdk-group-heading]]:px-3 [&_[cmdk-group-heading]]:pb-1.5 [&_[cmdk-group-heading]]:pt-3 [&_[cmdk-group-heading]]:font-mono [&_[cmdk-group-heading]]:text-2xs [&_[cmdk-group-heading]]:uppercase [&_[cmdk-group-heading]]:tracking-[0.14em] [&_[cmdk-group-heading]]:text-fg-3';

  return (
    <RD.Root open={open} onOpenChange={setOpen}>
      <RD.Portal>
        <RD.Overlay className="tp-overlay fixed inset-0 z-[60] flex items-start justify-center overflow-y-auto bg-bg/70 p-4 pt-[10vh] backdrop-blur-sm">
          <RD.Content
            aria-describedby={undefined}
            className="tp-dialog w-full max-w-xl overflow-hidden rounded-xl border border-line/20 bg-surface-2 text-fg shadow-pop outline-none"
          >
            <RD.Title className="sr-only">Command palette</RD.Title>
            <Command label="Command palette" loop>
              <div className="flex items-center gap-3 border-b border-line/15 px-4">
                <Search className="h-4 w-4 shrink-0 text-fg-3" aria-hidden />
                <Command.Input
                  value={query}
                  onValueChange={setQuery}
                  placeholder="Jump to a page or a route"
                  className="h-14 w-full bg-transparent text-base text-fg outline-none placeholder:text-fg-3 md:text-sm"
                />
                <Kbd>Esc</Kbd>
              </div>
              <Command.List className={`max-h-[min(24rem,55vh)] overflow-y-auto p-2 ${groupHeading}`}>
                <Command.Empty className="px-4 py-10 text-center text-sm text-fg-3">
                  Nothing matches that. Try a page name or a route like Delhi to Goa.
                </Command.Empty>

                {typedRoute ? (
                  <Command.Group heading="Plan" forceMount>
                    <Item
                      forceMount
                      value={`plan-typed-${typedRoute[0]}-${typedRoute[1]}`}
                      icon={Plane}
                      hint="Route"
                      onSelect={run(() => navigate(planPath(typedRoute[0], typedRoute[1])))}
                    >
                      Plan {typedRoute[0]} to {typedRoute[1]}
                    </Item>
                  </Command.Group>
                ) : null}

                <Command.Group heading="Go to">
                  {navFor(user?.role).map((item) => (
                    <Item
                      key={item.to}
                      value={item.label}
                      keywords={['go to', 'page']}
                      icon={item.icon}
                      onSelect={run(() => navigate(item.to))}
                    >
                      {item.label}
                    </Item>
                  ))}
                </Command.Group>

                <Command.Group heading="Plan a trip">
                  {QUICK_ROUTES.map(([from, to]) => (
                    <Item
                      key={`${from}-${to}`}
                      value={`plan ${from} to ${to}`}
                      icon={Plane}
                      onSelect={run(() => navigate(planPath(from, to, true)))}
                    >
                      Plan {from} to {to}
                    </Item>
                  ))}
                </Command.Group>

                <Command.Group heading="Appearance">
                  <Item value="theme light" keywords={['appearance', 'day']} icon={Sun} hint={theme === 'light' ? 'On' : undefined} onSelect={run(() => setTheme('light'))}>
                    Light theme
                  </Item>
                  <Item value="theme dark" keywords={['appearance', 'night']} icon={Moon} hint={theme === 'dark' ? 'On' : undefined} onSelect={run(() => setTheme('dark'))}>
                    Dark theme
                  </Item>
                  <Item value="theme system" keywords={['appearance', 'auto']} icon={Monitor} hint={theme === 'system' ? 'On' : undefined} onSelect={run(() => setTheme('system'))}>
                    Match my device
                  </Item>
                </Command.Group>

                <Command.Group heading="Account">
                  <Item
                    value="sign out"
                    keywords={['log out', 'logout']}
                    icon={LogOut}
                    onSelect={run(() => {
                      void logout().then(() => navigate('/login'));
                    })}
                  >
                    Sign out
                  </Item>
                </Command.Group>
              </Command.List>
              <div className="flex items-center justify-between gap-3 border-t border-line/15 px-4 py-2.5 text-[13px] text-fg-3">
                <span className="flex items-center gap-1.5">
                  <Kbd>{'↑'}</Kbd>
                  <Kbd>{'↓'}</Kbd> move
                </span>
                <span className="flex items-center gap-1.5">
                  <Kbd>{'↵'}</Kbd> open
                </span>
              </div>
            </Command>
          </RD.Content>
        </RD.Overlay>
      </RD.Portal>
    </RD.Root>
  );
}
