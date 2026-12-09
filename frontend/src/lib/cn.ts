import { clsx, type ClassValue } from 'clsx';
import { extendTailwindMerge } from 'tailwind-merge';

/**
 * Class merging that knows TripPilot's own utilities.
 *
 * Without the extension, tailwind-merge reads `text-2xs` as a text *colour* (so it
 * would be dropped next to `text-fg`) and `shadow-card` / `bg-horizon` as colours too.
 */
const twMerge = extendTailwindMerge({
  extend: {
    theme: {
      text: ['2xs'],
      shadow: ['card', 'pop', 'glow', 'inset'],
    },
    classGroups: {
      'bg-image': [{ bg: ['brand-gradient', 'horizon'] }],
      'font-family': [{ font: ['display', 'sans', 'mono'] }],
    },
  },
});

/** Join class names and resolve Tailwind conflicts: later classes win. */
export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}
