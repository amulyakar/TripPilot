import { LogOut, Search, Settings as SettingsIcon, ShieldCheck } from 'lucide-react';
import { motion, useReducedMotion } from 'motion/react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, Outlet, ScrollRestoration, useLocation, useMatch, useNavigate } from 'react-router-dom';

import { useAuth } from '@/auth/AuthContext';
import { cn } from '@/lib/cn';
import { firstName } from '@/lib/format';
import { Logo, LogoMark } from '@/ui/brand/Logo';
import { ThemeToggle } from '@/ui/brand/ThemeToggle';
import { Avatar, Badge } from '@/ui/Display';
import { Kbd } from '@/ui/Misc';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
  Tooltip,
} from '@/ui/Overlays';
import { toast } from '@/ui/Toaster';

import { CommandPalette, CommandPaletteProvider, useCommandPalette } from './CommandPalette';
import { navFor, titleForPath, type NavItem } from './nav';
import { TitleSlotContext } from './TopBarTitle';

type NavVariant = 'sidebar' | 'rail' | 'tab';

function NavItemLink({ item, variant, layoutId }: { item: NavItem; variant: NavVariant; layoutId: string }) {
  const reduce = useReducedMotion();
  // Not <NavLink>: its className callback cannot pass through the tooltip trigger's Slot.
  const isActive = Boolean(useMatch({ path: item.to, end: item.end ?? false }));
  const Icon = item.icon;
  const transition = reduce ? { duration: 0 } : { type: 'spring' as const, stiffness: 500, damping: 40 };

  const link = (
    <Link
      to={item.to}
      aria-current={isActive ? 'page' : undefined}
      aria-label={variant === 'rail' ? item.label : undefined}
      className={cn(
        'relative flex items-center transition-colors duration-200',
        variant === 'sidebar' && 'h-11 gap-3 rounded-md px-3 text-sm font-medium',
        variant === 'rail' && 'h-12 w-12 justify-center rounded-md',
        variant === 'tab' && 'h-14 min-w-0 flex-1 flex-col justify-center gap-1 text-[11px] font-medium',
        isActive ? (variant === 'tab' ? 'text-brand' : 'text-fg') : 'text-fg-3 hover:text-fg-2',
        variant !== 'tab' && !isActive && 'hover:bg-surface-2/70',
      )}
    >
      {isActive && variant !== 'tab' ? (
        <motion.span
          layoutId={layoutId}
          transition={transition}
          className="absolute inset-0 rounded-md bg-surface-2 shadow-inset ring-1 ring-line/10"
        />
      ) : null}
      {isActive && variant === 'sidebar' ? (
        <motion.span
          layoutId={`${layoutId}-bar`}
          transition={transition}
          className="absolute inset-y-2.5 left-0 w-[3px] rounded-full bg-brand-gradient"
        />
      ) : null}
      {isActive && variant === 'tab' ? (
        <motion.span
          layoutId={layoutId}
          transition={transition}
          className="absolute inset-x-5 top-0 h-0.5 rounded-full bg-brand-gradient"
        />
      ) : null}
      <Icon className={cn('relative shrink-0', variant === 'tab' ? 'h-5 w-5' : 'h-[18px] w-[18px]')} aria-hidden />
      {variant === 'rail' ? null : (
        <span className="relative truncate">{variant === 'tab' ? item.short : item.label}</span>
      )}
    </Link>
  );
  return variant === 'rail' ? (
    <Tooltip content={item.label} side="right">
      {link}
    </Tooltip>
  ) : (
    link
  );
}

function SandboxNote() {
  return (
    <div className="rounded-lg border border-line/15 bg-surface/60 p-3.5">
      <div className="flex items-center gap-2 text-[13px] font-medium text-fg">
        <ShieldCheck className="h-4 w-4 text-teal" aria-hidden />
        Sandbox mode
      </div>
      <p className="mt-1 text-[13px] leading-5 text-fg-3">Bookings are tests. No money moves.</p>
    </div>
  );
}

function isMac(): boolean {
  try {
    return /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent);
  } catch {
    return false;
  }
}

function SearchTrigger() {
  const { setOpen } = useCommandPalette();
  const mac = useMemo(isMac, []);
  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        aria-label="Search and jump to"
        className="hidden h-10 w-64 items-center gap-2.5 rounded-full border border-line/15 bg-surface-2/60 px-4 text-sm text-fg-3 transition-colors hover:border-line/30 hover:text-fg-2 md:flex lg:w-80"
      >
        <Search className="h-4 w-4" aria-hidden />
        <span className="flex-1 text-left">Search or jump to</span>
        <span className="flex items-center gap-1">
          <Kbd>{mac ? '⌘' : 'Ctrl'}</Kbd>
          <Kbd>K</Kbd>
        </span>
      </button>
      <button
        type="button"
        onClick={() => setOpen(true)}
        aria-label="Search and jump to"
        className="flex h-11 w-11 items-center justify-center rounded-full text-fg-2 transition-colors hover:bg-surface-2 hover:text-fg md:hidden"
      >
        <Search className="h-[18px] w-[18px]" aria-hidden />
      </button>
    </>
  );
}

function UserMenu() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  if (!user) return null;

  async function signOut() {
    await logout();
    toast.message('Signed out. See you on the next trip.');
    navigate('/login');
  }

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button
          type="button"
          aria-label={`Account menu for ${user.name}`}
          className="flex h-11 w-11 items-center justify-center rounded-full transition-transform active:scale-95 md:h-10 md:w-10"
        >
          <Avatar name={user.name} size="sm" />
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent className="w-64">
        <DropdownMenuLabel className="flex flex-col gap-0.5 pb-2">
          <span className="flex items-center gap-2 text-sm font-medium text-fg">
            {user.name}
            {user.role === 'admin' ? (
              <Badge tone="brand" className="px-2 py-0 text-[10px]">
                Admin
              </Badge>
            ) : null}
          </span>
          <span className="truncate text-[13px] text-fg-3">{user.email}</span>
        </DropdownMenuLabel>
        <DropdownMenuSeparator />
        <DropdownMenuItem icon={SettingsIcon} onSelect={() => navigate('/settings')}>
          Settings
        </DropdownMenuItem>
        <DropdownMenuItem icon={LogOut} destructive onSelect={() => void signOut()}>
          Sign out
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function ShellFrame() {
  const { user } = useAuth();
  const location = useLocation();
  const reduce = useReducedMotion();
  const mainRef = useRef<HTMLElement>(null);
  const firstRender = useRef(true);
  const items = navFor(user?.role);

  const [slotEl, setSlotEl] = useState<HTMLElement | null>(null);
  const [overrides, setOverrides] = useState(0);
  const register = useCallback((delta: number) => setOverrides((n) => Math.max(0, n + delta)), []);
  const slot = useMemo(() => ({ el: slotEl, register }), [slotEl, register]);

  // After a route change, move focus to the page so keyboard and screen-reader users start at the top.
  useEffect(() => {
    if (firstRender.current) {
      firstRender.current = false;
      return;
    }
    mainRef.current?.focus({ preventScroll: true });
  }, [location.pathname]);

  return (
    <TitleSlotContext.Provider value={slot}>
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[100] focus:rounded-md focus:bg-brand focus:px-4 focus:py-2 focus:text-sm focus:font-medium focus:text-brand-ink"
      >
        Skip to content
      </a>

      {/* Desktop sidebar */}
      <aside className="fixed inset-y-0 left-0 z-40 hidden w-64 flex-col border-r border-line/10 bg-bg/80 px-4 py-5 backdrop-blur-xl lg:flex">
        <Link to="/" aria-label="TripPilot, home" className="rounded-md px-2 py-1">
          <Logo size={30} />
        </Link>
        <nav aria-label="Main" className="mt-8 flex flex-col gap-1">
          {items.map((item) => (
            <NavItemLink key={item.to} item={item} variant="sidebar" layoutId="nav-sidebar" />
          ))}
        </nav>
        <div className="mt-auto">
          <SandboxNote />
        </div>
      </aside>

      {/* Tablet icon rail */}
      <aside className="fixed inset-y-0 left-0 z-40 hidden w-[72px] flex-col items-center border-r border-line/10 bg-bg/80 py-5 backdrop-blur-xl md:flex lg:hidden">
        <Link to="/" aria-label="TripPilot, home" className="rounded-md p-1">
          <LogoMark size={32} aria-hidden />
        </Link>
        <nav aria-label="Main" className="mt-8 flex flex-col items-center gap-1.5">
          {items.map((item) => (
            <NavItemLink key={item.to} item={item} variant="rail" layoutId="nav-rail" />
          ))}
        </nav>
      </aside>

      <div className="min-h-screen overflow-x-clip md:pl-[72px] lg:pl-64">
        <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-line/10 bg-bg/75 px-4 backdrop-blur-xl md:h-16 md:px-8">
          <Link to="/" aria-label="TripPilot, home" className="rounded-md md:hidden">
            <Logo size={28} />
          </Link>
          <div className="hidden min-w-0 flex-1 items-center md:flex">
            <div ref={setSlotEl} className="min-w-0 truncate font-display text-lg font-medium text-fg" />
            {overrides === 0 ? (
              <span className="truncate font-display text-lg font-medium text-fg">{titleForPath(location.pathname)}</span>
            ) : null}
          </div>
          <div className="flex-1 md:hidden" />
          <SearchTrigger />
          <ThemeToggle />
          <UserMenu />
        </header>

        <main
          id="main"
          ref={mainRef}
          tabIndex={-1}
          aria-label={user ? `${titleForPath(location.pathname)}, signed in as ${firstName(user.name)}` : undefined}
          className="pb-[calc(4.5rem+env(safe-area-inset-bottom))] outline-none md:pb-0"
        >
          <motion.div
            key={location.pathname}
            initial={reduce ? false : { opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.22, ease: [0.22, 1, 0.36, 1] }}
          >
            <Outlet />
          </motion.div>
        </main>
      </div>

      {/* Phone tab bar */}
      <nav
        aria-label="Main"
        className="fixed inset-x-0 bottom-0 z-40 flex border-t border-line/10 bg-bg/85 pb-[env(safe-area-inset-bottom)] backdrop-blur-xl md:hidden"
      >
        {items.map((item) => (
          <NavItemLink key={item.to} item={item} variant="tab" layoutId="nav-tab" />
        ))}
      </nav>

      <CommandPalette />
      <ScrollRestoration />
    </TitleSlotContext.Provider>
  );
}

/** The signed-in frame: sidebar, icon rail or tab bar, top bar, command palette and the page. */
export function AppShell() {
  return (
    <CommandPaletteProvider>
      <ShellFrame />
    </CommandPaletteProvider>
  );
}
