import { Moon, Sun } from 'lucide-react';
import { AnimatePresence, motion, useReducedMotion } from 'motion/react';

import { cn } from '@/lib/cn';

import { Tooltip } from '../Overlays';
import { useTheme } from './useTheme';

/** One click flips between light and dark. "System" lives in Settings and the command palette. */
export function ThemeToggle({ className }: { className?: string }) {
  const { resolved, setTheme } = useTheme();
  const reduce = useReducedMotion();
  const next = resolved === 'dark' ? 'light' : 'dark';
  const label = `Switch to ${next} theme`;
  return (
    <Tooltip content={label}>
      <button
        type="button"
        aria-label={label}
        onClick={() => setTheme(next)}
        className={cn(
          'relative flex h-11 w-11 items-center justify-center rounded-full text-fg-2 transition-colors duration-200',
          'hover:bg-surface-2 hover:text-fg active:scale-95 md:h-10 md:w-10',
          className,
        )}
      >
        <AnimatePresence initial={false} mode="wait">
          <motion.span
            key={resolved}
            initial={reduce ? false : { rotate: -70, opacity: 0, scale: 0.6 }}
            animate={{ rotate: 0, opacity: 1, scale: 1 }}
            exit={reduce ? undefined : { rotate: 70, opacity: 0, scale: 0.6 }}
            transition={{ duration: 0.18 }}
            className="flex"
          >
            {resolved === 'dark' ? <Moon className="h-[18px] w-[18px]" aria-hidden /> : <Sun className="h-[18px] w-[18px]" aria-hidden />}
          </motion.span>
        </AnimatePresence>
      </button>
    </Tooltip>
  );
}
