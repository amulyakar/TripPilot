import { Monitor, Moon, Sun } from 'lucide-react';

import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  SegmentedControl,
  useTheme,
  type Theme,
} from '@/ui';

const OPTIONS: { value: Theme; label: string; icon: typeof Sun }[] = [
  { value: 'system', label: 'System', icon: Monitor },
  { value: 'dark', label: 'Dark', icon: Moon },
  { value: 'light', label: 'Light', icon: Sun },
];

const SWATCHES = [
  { name: 'Page', className: 'bg-bg' },
  { name: 'Card', className: 'bg-surface' },
  { name: 'Raised', className: 'bg-surface-3' },
  { name: 'Accent', className: 'bg-brand' },
  { name: 'Confirmed', className: 'bg-teal' },
  { name: 'Warning', className: 'bg-warning' },
];

export function AppearanceCard() {
  const { theme, resolved, setTheme } = useTheme();

  return (
    <Card>
      <CardHeader>
        <CardTitle>Appearance</CardTitle>
        <CardDescription>Dark is easier at night; light is easier in a bright room.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-5">
        <SegmentedControl<Theme>
          aria-label="Theme"
          value={theme}
          onValueChange={setTheme}
          options={OPTIONS.map(({ value, label, icon }) => ({ value, label, icon }))}
        />
        <p className="text-[13px] text-fg-3" aria-live="polite">
          Showing the <span className="font-medium text-fg-2">{resolved}</span> theme
          {theme === 'system' ? ', following your device.' : '.'}
        </p>
        <ul className="flex flex-wrap gap-3" aria-label="Current palette">
          {SWATCHES.map((swatch) => (
            <li key={swatch.name} className="flex flex-col items-center gap-1.5">
              <span aria-hidden className={`${swatch.className} size-9 rounded-full ring-1 ring-line/25`} />
              <span className="font-mono text-2xs uppercase tracking-wider text-fg-3">{swatch.name}</span>
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}
