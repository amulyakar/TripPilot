/**
 * /_design: a kitchen sink of every primitive and signature component, in every variant.
 * Dev only (the route exists when `import.meta.env.DEV`). Use it with both themes for visual QA.
 */
import { AxiosError, type AxiosResponse } from 'axios';
import {
  ArrowRight,
  Bell,
  Calendar,
  Download,
  Inbox,
  Mail,
  MapPin,
  Plane,
  Search,
  Settings,
  Sparkles,
  Trash2,
  Utensils,
} from 'lucide-react';
import { useState, type ReactNode } from 'react';

import { cn } from '@/lib/cn';
import { formatDuration, formatMoney } from '@/lib/format';
import {
  Avatar,
  Badge,
  Barcode,
  BudgetRing,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
  Chip,
  DateRangePicker,
  DestinationArt,
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
  EmptyState,
  ErrorState,
  Field,
  Input,
  Kbd,
  Logo,
  LogoMark,
  NumberStepper,
  Popover,
  PopoverContent,
  PopoverTrigger,
  Progress,
  RouteLine,
  SegmentedControl,
  Select,
  Separator,
  Skeleton,
  Slider,
  Spinner,
  Stamp,
  Switch,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
  Textarea,
  ThemeToggle,
  Ticket,
  Tooltip,
  toast,
  useTheme,
  type BadgeTone,
  type BadgeVariant,
  type DateRangeValue,
  type Theme,
} from '@/ui';
import { DESTINATION_MOODS } from '@/ui/travel/DestinationArt';

import { PageContainer } from '../PageHeader';

function Section({ id, title, note, children }: { id: string; title: string; note?: string; children: ReactNode }) {
  return (
    <section id={id} aria-labelledby={`${id}-h`} className="scroll-mt-24 border-t border-line/10 py-10 first:border-t-0">
      <h2 id={`${id}-h`} className="font-display text-[28px] font-medium leading-tight text-fg">
        {title}
      </h2>
      {note ? <p className="mt-1.5 max-w-2xl text-sm leading-6 text-fg-3">{note}</p> : null}
      <div className="mt-6">{children}</div>
    </section>
  );
}

function Row({ label, children, className }: { label?: string; children: ReactNode; className?: string }) {
  return (
    <div className="mb-5 last:mb-0">
      {label ? <p className="mb-2.5 font-mono text-2xs uppercase tracking-[0.14em] text-fg-3">{label}</p> : null}
      <div className={cn('flex flex-wrap items-center gap-3', className)}>{children}</div>
    </div>
  );
}

const SWATCHES: Array<[string, string, string]> = [
  ['bg', 'bg-bg', 'text-fg'],
  ['surface', 'bg-surface', 'text-fg'],
  ['surface-2', 'bg-surface-2', 'text-fg'],
  ['surface-3', 'bg-surface-3', 'text-fg'],
  ['brand', 'bg-brand', 'text-brand-ink'],
  ['brand-2', 'bg-brand-2', 'text-brand-ink'],
  ['teal', 'bg-teal', 'text-brand-ink'],
  ['sky', 'bg-sky', 'text-brand-ink'],
  ['violet', 'bg-violet', 'text-brand-ink'],
  ['success', 'bg-success', 'text-brand-ink'],
  ['warning', 'bg-warning', 'text-brand-ink'],
  ['danger', 'bg-danger', 'text-brand-ink'],
];

const TONES: BadgeTone[] = ['neutral', 'brand', 'success', 'warning', 'danger', 'info', 'violet'];
const VARIANTS: BadgeVariant[] = ['soft', 'solid', 'outline'];

function fakeHttpError(status: number, detail?: string) {
  return new AxiosError('failed', 'ERR_BAD_RESPONSE', undefined, undefined, {
    status,
    statusText: '',
    data: detail ? { detail } : {},
    headers: {},
    config: {} as AxiosResponse['config'],
  } as AxiosResponse);
}

export default function DesignPage() {
  const { theme, setTheme } = useTheme();
  const [seg, setSeg] = useState('flights');
  const [chips, setChips] = useState<Record<string, boolean>>({ Beaches: true, Food: false, History: true, Nature: false });
  const [range, setRange] = useState<DateRangeValue>({ from: '2026-12-20', to: '2026-12-24' });
  const [emptyRange, setEmptyRange] = useState<DateRangeValue>({});
  const [travellers, setTravellers] = useState(2);
  const [currency, setCurrency] = useState('INR');
  const [on, setOn] = useState(true);
  const [slider, setSlider] = useState([60000]);
  const [bounds, setBounds] = useState([20000, 90000]);
  const [tab, setTab] = useState('day-1');
  const [text, setText] = useState('');
  const [loading, setLoading] = useState(false);
  const today = new Date();
  const minDate = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}`;

  const days = Array.from({ length: 12 }, (_, i) => `day-${i + 1}`);

  return (
    <div className="min-h-screen bg-bg text-fg">
      <header className="glass sticky top-0 z-40 border-x-0 border-t-0">
        <div className="mx-auto flex h-16 max-w-[1280px] items-center gap-4 px-4 md:px-8">
          <Logo size={28} />
          <span className="hidden font-mono text-2xs uppercase tracking-[0.16em] text-fg-3 sm:inline">Design kit</span>
          <div className="ml-auto flex items-center gap-2">
            <div className="hidden sm:block">
            <SegmentedControl<Theme>
              aria-label="Theme"
              size="sm"
              value={theme}
              onValueChange={setTheme}
              options={[
                { value: 'system', label: 'System' },
                { value: 'dark', label: 'Dark' },
                { value: 'light', label: 'Light' },
              ]}
            />
            </div>
            <ThemeToggle />
          </div>
        </div>
      </header>

      <PageContainer>
        <div className="pb-4">
          <p className="mb-2 font-mono text-2xs uppercase tracking-[0.18em] text-brand">Dev only</p>
          <h1 className="font-display-soft text-[44px] font-medium leading-[1.08] md:text-[64px]">The boarding pass kit</h1>
          <p className="mt-4 max-w-xl text-base leading-7 text-fg-2">
            Every primitive and signature component in every variant. Flip the theme above and look at both.
          </p>
        </div>

        <Section id="brand" title="Brand and palette">
          <Row label="Logo at 16, 24, 32, 64 px">
            <LogoMark size={16} />
            <LogoMark size={24} />
            <LogoMark size={32} />
            <LogoMark size={64} />
            <Logo size={28} />
            <Logo size={44} />
          </Row>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
            {SWATCHES.map(([name, bg, fg]) => (
              <div key={name} className={cn('flex h-20 items-end rounded-lg border border-line/15 p-3', bg, fg)}>
                <span className="font-mono text-2xs uppercase tracking-wider">{name}</span>
              </div>
            ))}
          </div>
          <div className="mt-6 grid gap-1">
            <p className="font-display text-[64px] leading-none">64 Display</p>
            <p className="font-display text-[44px] leading-none">44 Display</p>
            <p className="font-display text-[32px] leading-tight">32 Display, soft serif</p>
            <p className="font-display text-2xl">24 Heading</p>
            <p className="text-xl">20 Subheading in Inter</p>
            <p className="text-lg">18 Lead copy in Inter</p>
            <p className="text-base">16 Body copy: say where, we handle the rest.</p>
            <p className="text-sm">14 Interface text and controls</p>
            <p className="text-[13px] text-fg-2">13 Meta, helper text and captions</p>
            <p className="font-mono text-2xs uppercase tracking-[0.14em] text-fg-3">11 Mono label, wide tracking</p>
            <p className="tabular font-mono text-lg">06:15 &rarr; 08:50 &middot; {formatDuration(155)} &middot; {formatMoney(60000, 'INR')}</p>
          </div>
        </Section>

        <Section id="buttons" title="Buttons" note="One primary per view. Hover, press, focus with Tab, disabled and loading are all live.">
          <Row label="Variants">
            <Button variant="primary">Plan my trip</Button>
            <Button variant="secondary">Secondary</Button>
            <Button variant="outline">Outline</Button>
            <Button variant="ghost">Ghost</Button>
            <Button variant="danger">Cancel booking</Button>
            <Button variant="link">Link style</Button>
          </Row>
          <Row label="Sizes">
            <Button variant="primary" size="sm">Small</Button>
            <Button variant="primary" size="md">Medium</Button>
            <Button variant="primary" size="lg">Large</Button>
            <Button variant="secondary" size="icon" aria-label="Notifications"><Bell className="h-4 w-4" /></Button>
          </Row>
          <Row label="Icons, loading, disabled">
            <Button variant="primary" leftIcon={Plane} rightIcon={ArrowRight}>Plan Delhi to Goa</Button>
            <Button variant="secondary" leftIcon={Download}>Download PDF</Button>
            <Button
              variant="primary"
              loading={loading}
              onClick={() => {
                setLoading(true);
                setTimeout(() => setLoading(false), 1800);
              }}
            >
              {loading ? 'Planning' : 'Click to load'}
            </Button>
            <Button variant="outline" disabled>Disabled</Button>
            <Button variant="primary" disabled>Disabled primary</Button>
            <Button asChild variant="outline" leftIcon={Settings}>
              <a href="#buttons">As a link</a>
            </Button>
          </Row>
        </Section>

        <Section id="choices" title="Chips and segmented control">
          <Row label="Chips (interests)">
            {Object.keys(chips).map((name) => (
              <Chip key={name} icon={name === 'Food' ? Utensils : Sparkles} selected={chips[name]} onSelectedChange={(v) => setChips((c) => ({ ...c, [name]: v }))}>
                {name}
              </Chip>
            ))}
            <Chip disabled>Disabled</Chip>
          </Row>
          <Row label="Segmented control (arrow keys move)">
            <SegmentedControl
              aria-label="Show"
              value={seg}
              onValueChange={setSeg}
              options={[
                { value: 'flights', label: 'Flights', icon: Plane },
                { value: 'hotel', label: 'Hotel', icon: MapPin },
                { value: 'days', label: 'Days', icon: Calendar },
              ]}
            />
          </Row>
        </Section>

        <Section id="forms" title="Forms">
          <div className="grid gap-6 md:grid-cols-2">
            <Field label="From" hint="A city or an airport code.">
              <Input placeholder="Delhi" leftIcon={MapPin} />
            </Field>
            <Field label="Email" error="That does not look like an email address.">
              <Input defaultValue="asha@" leftIcon={Mail} />
            </Field>
            <Field label="Disabled">
              <Input disabled defaultValue="Locked value" />
            </Field>
            <Field label="Budget" hint="Total for everyone.">
              <Input inputMode="numeric" defaultValue="60,000" rightSlot={<span className="text-[13px]">INR</span>} />
            </Field>
            <Field label="Currency">
              <Select
                value={currency}
                onValueChange={setCurrency}
                options={[
                  { value: 'INR', label: 'INR, Indian rupee' },
                  { value: 'USD', label: 'USD, US dollar' },
                  { value: 'EUR', label: 'EUR, euro' },
                  { value: 'GBP', label: 'GBP, pound sterling' },
                ]}
              />
            </Field>
            <Field label="Select with an error" error="Pick one to continue.">
              <Select value="" onValueChange={() => {}} options={[{ value: 'a', label: 'Option A' }]} placeholder="Choose" />
            </Field>
            <Field label="Dates" hint="Past days are disabled. Up to 21 nights.">
              <DateRangePicker value={range} onChange={setRange} minDate={minDate} maxNights={21} />
            </Field>
            <Field label="Dates, empty">
              <DateRangePicker value={emptyRange} onChange={setEmptyRange} minDate={minDate} maxNights={21} placeholder="Add dates" />
            </Field>
            <Field label="Travellers">
              <div className="rounded-md border border-line/20 bg-surface-2/70 px-4 py-2">
                <NumberStepper label="Travellers" showLabel unit={travellers === 1 ? 'traveller' : 'travellers'} value={travellers} onValueChange={setTravellers} min={1} max={9} />
              </div>
            </Field>
            <Field label="Notes" hint={`${text.length} of 8,000`}>
              <Textarea placeholder="Describe the trip in your own words" value={text} onChange={(e) => setText(e.target.value)} />
            </Field>
            <div className="grid gap-4">
              <div className="flex items-center gap-3">
                <Switch checked={on} onCheckedChange={setOn} aria-label="Refundable only" />
                <span className="text-sm text-fg-2">Refundable only: {on ? 'on' : 'off'}</span>
              </div>
              <div className="flex items-center gap-3">
                <Switch checked={false} onCheckedChange={() => {}} disabled aria-label="Disabled switch" />
                <span className="text-sm text-fg-3">Disabled</span>
              </div>
            </div>
            <div className="grid gap-4">
              <div>
                <p className="mb-1 text-[13px] text-fg-2">Budget: {formatMoney(slider[0], 'INR')}</p>
                <Slider value={slider} onValueChange={setSlider} min={10000} max={200000} step={5000} aria-label="Budget" />
              </div>
              <div>
                <p className="mb-1 text-[13px] text-fg-2">Range: {formatMoney(bounds[0], 'INR')} to {formatMoney(bounds[1], 'INR')}</p>
                <Slider value={bounds} onValueChange={setBounds} min={0} max={200000} step={5000} thumbLabels={['Minimum', 'Maximum']} />
              </div>
            </div>
          </div>
        </Section>

        <Section id="overlays" title="Overlays and menus">
          <Row>
            {(['sm', 'md', 'lg'] as const).map((size) => (
              <Dialog key={size}>
                <DialogTrigger asChild>
                  <Button variant="secondary">Dialog {size}</Button>
                </DialogTrigger>
                <DialogContent size={size}>
                  <DialogHeader>
                    <DialogTitle>Approve this booking?</DialogTitle>
                    <DialogDescription>Flight, hotel and a sandbox note. Nothing real is charged.</DialogDescription>
                  </DialogHeader>
                  <p className="text-sm leading-6 text-fg-2">Total for 2 travellers: {formatMoney(48250, 'INR')}. Test booking, no money moves.</p>
                  <DialogFooter>
                    <DialogClose asChild>
                      <Button variant="ghost">Deny</Button>
                    </DialogClose>
                    <DialogClose asChild>
                      <Button variant="primary">Approve</Button>
                    </DialogClose>
                  </DialogFooter>
                </DialogContent>
              </Dialog>
            ))}
            <Popover>
              <PopoverTrigger asChild>
                <Button variant="outline">Popover</Button>
              </PopoverTrigger>
              <PopoverContent className="w-72">
                <p className="font-display text-lg">Travellers</p>
                <NumberStepper label="Adults" showLabel value={travellers} onValueChange={setTravellers} min={1} max={9} className="mt-3" />
              </PopoverContent>
            </Popover>
            <Tooltip content="A tooltip, on hover and focus">
              <Button variant="outline">Tooltip</Button>
            </Tooltip>
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button variant="outline">Menu</Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent>
                <DropdownMenuLabel>Trip actions</DropdownMenuLabel>
                <DropdownMenuItem icon={Download}>Download PDF</DropdownMenuItem>
                <DropdownMenuItem icon={Search}>Plan again</DropdownMenuItem>
                <DropdownMenuSeparator />
                <DropdownMenuItem icon={Trash2} destructive>Delete trip</DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </Row>
          <Row label="Toasts">
            <Button variant="secondary" onClick={() => toast.success('Summary copied')}>Success</Button>
            <Button variant="secondary" onClick={() => toast.error('Could not reach the server')}>Error</Button>
            <Button variant="secondary" onClick={() => toast.info('Prices are cached for an hour')}>Info</Button>
            <Button variant="secondary" onClick={() => toast.message('Signed out')}>Message</Button>
          </Row>
        </Section>

        <Section id="tabs" title="Tabs" note="The indicator glides between triggers. Twelve days scroll sideways on a phone.">
          <Row label="Underline (day tabs)">
            <div className="w-full">
              <Tabs value={tab} onValueChange={setTab}>
                <TabsList aria-label="Days">
                  {days.map((d, i) => (
                    <TabsTrigger key={d} value={d}>
                      Day {i + 1}
                    </TabsTrigger>
                  ))}
                </TabsList>
                {days.slice(0, 3).map((d, i) => (
                  <TabsContent key={d} value={d}>
                    <Card variant="flat" className="p-4 text-sm text-fg-2">Plan for day {i + 1}: morning sights, a long lunch, a quiet evening.</Card>
                  </TabsContent>
                ))}
              </Tabs>
            </div>
          </Row>
          <Row label="Pill">
            <Tabs defaultValue="a">
              <TabsList variant="pill" aria-label="Sections">
                <TabsTrigger value="a">Flights</TabsTrigger>
                <TabsTrigger value="b">Hotel</TabsTrigger>
                <TabsTrigger value="c">Bookings</TabsTrigger>
              </TabsList>
            </Tabs>
          </Row>
        </Section>

        <Section id="data" title="Badges, avatars, progress and states">
          {VARIANTS.map((variant) => (
            <Row key={variant} label={`Badges, ${variant}`}>
              {TONES.map((tone) => (
                <Badge key={tone} tone={tone} variant={variant} dot={variant === 'soft'}>
                  {tone}
                </Badge>
              ))}
            </Row>
          ))}
          <Row label="Avatars">
            {['Yash Tiwari', 'Asha Rao', 'Demo User', 'Kabir', 'Mei Lin Zhang'].map((n) => (
              <Avatar key={n} name={n} />
            ))}
            <Avatar name="Small One" size="sm" />
            <Avatar name="Large One" size="lg" />
            <Kbd>Ctrl</Kbd>
            <Kbd>K</Kbd>
          </Row>
          <Row label="Progress">
            <div className="grid w-full max-w-md gap-4">
              <Progress value={25} aria-label="Quarter" />
              <Progress value={62} tone="teal" aria-label="Teal" />
              <Progress value={90} tone="warning" aria-label="Warning" />
              <Progress value={100} tone="danger" aria-label="Over" />
              <Progress value={0} indeterminate aria-label="Working" />
            </div>
          </Row>
          <Row label="Spinner and skeleton">
            <Spinner size="xs" />
            <Spinner size="sm" />
            <Spinner />
            <Spinner size="lg" className="text-brand" />
            <Skeleton className="h-10 w-48" />
            <Skeleton className="h-10 w-10 rounded-full" />
          </Row>
          <Separator className="my-6" />
          <div className="grid gap-4 md:grid-cols-2">
            <EmptyState icon={Inbox} title="No trips yet" description="Plan your first one and it will show up here." action={<Button variant="primary" leftIcon={Plane}>Plan a trip</Button>} />
            <ErrorState error={fakeHttpError(500)} onRetry={() => toast.message('Retrying')} />
            <ErrorState error={fakeHttpError(404, 'Trip not found')} compact />
            <ErrorState error={new AxiosError('Network Error', 'ERR_NETWORK')} onRetry={() => {}} compact />
          </div>
          <div className="mt-6 grid gap-4 md:grid-cols-2 lg:grid-cols-4">
            <Card><CardHeader><CardTitle>Default</CardTitle><CardDescription>A calm surface.</CardDescription></CardHeader><CardContent className="text-sm text-fg-2">Content sits here.</CardContent><CardFooter><Button size="sm" variant="secondary">Action</Button></CardFooter></Card>
            <Card variant="glass"><CardHeader><CardTitle>Glass</CardTitle><CardDescription>Overlays and hero only.</CardDescription></CardHeader><CardContent className="text-sm text-fg-2">Blurs what is behind it.</CardContent></Card>
            <Card variant="flat"><CardHeader><CardTitle>Flat</CardTitle><CardDescription>Quiet grouping.</CardDescription></CardHeader><CardContent className="text-sm text-fg-2">No shadow.</CardContent></Card>
            <Card variant="brand" interactive tabIndex={0}><CardHeader><CardTitle>Brand, interactive</CardTitle><CardDescription>Lifts on hover.</CardDescription></CardHeader><CardContent className="text-sm text-fg-2">Warm wash.</CardContent></Card>
          </div>
        </Section>

        <Section id="tickets" title="Tickets and stamps" note="Notches are cut from the shape, so the ticket works on any background. It stacks when narrow and puts the stub on the right when wide.">
          <div className="grid gap-8">
            <Ticket
              stamp={<Stamp>Sandbox &middot; Test booking</Stamp>}
              main={
                <div className="flex flex-col gap-6 pt-6 sm:pt-0">
                  <div className="flex items-center justify-between gap-3">
                    <p className="font-mono text-2xs uppercase tracking-[0.16em] text-fg-3">IndiGo &middot; 6E 2041</p>
                  </div>
                  <RouteLine from="DEL" to="GOI" fromLabel="Delhi" toLabel="Goa" duration={formatDuration(155)} stops={0} animated size="lg" />
                  <div className="flex gap-8">
                    <div><p className="font-mono text-2xs uppercase tracking-wider text-fg-3">Departs</p><p className="tabular font-display text-2xl">06:15</p></div>
                    <div><p className="font-mono text-2xs uppercase tracking-wider text-fg-3">Arrives</p><p className="tabular font-display text-2xl">08:50</p></div>
                  </div>
                </div>
              }
              stub={
                <div className="flex h-full flex-col justify-between gap-5">
                  <div><p className="font-mono text-2xs uppercase tracking-wider text-fg-3">Per person</p><p className="tabular font-display text-3xl">{formatMoney(6420, 'INR')}</p><p className="mt-1 text-[13px] text-fg-3">{formatMoney(12840, 'INR')} for 2</p></div>
                  <Barcode value="6E2041-DEL-GOI-2026-12-20" />
                </div>
              }
            />
            <div className="grid gap-8 lg:grid-cols-2">
              <Ticket
                tone="teal"
                stamp={<Stamp tone="teal" rotate={6}>Confirmed</Stamp>}
                main={
                  <div className="pt-8 sm:pt-6">
                    <p className="font-mono text-2xs uppercase tracking-[0.16em] text-fg-3">Hotel voucher</p>
                    <p className="mt-2 font-display text-2xl">The Leela Goa</p>
                    <p className="mt-1 text-sm text-fg-2">4 nights, 20 to 24 Dec</p>
                  </div>
                }
                stub={<div className="flex items-center justify-between gap-4"><div><p className="font-mono text-2xs uppercase tracking-wider text-fg-3">Confirmation</p><p className="font-mono text-lg">test</p></div><Barcode value="hotel-voucher" className="max-w-[110px]" /></div>}
              />
              <Ticket
                tone="brand"
                stamp={<Stamp tone="danger" rotate={-4}>Skipped</Stamp>}
                main={
                  <div className="pt-8 sm:pt-6">
                    <p className="font-mono text-2xs uppercase tracking-[0.16em] text-fg-3">Return flight</p>
                    <p className="mt-2 font-display text-2xl">Goa to Delhi</p>
                    <p className="mt-1 text-sm text-fg-2">Not booked: over the budget gate.</p>
                  </div>
                }
              />
            </div>
            <Row label="Stamps">
              <Stamp>Sandbox</Stamp>
              <Stamp tone="teal">Booked</Stamp>
              <Stamp tone="danger" rotate={5}>Failed</Stamp>
              <Stamp rotate={-14}>Test booking, no money moved</Stamp>
            </Row>
          </div>
        </Section>

        <Section id="routes" title="Route lines and barcodes">
          <div className="grid max-w-2xl gap-8">
            <RouteLine from="DEL" to="GOI" fromLabel="Delhi" toLabel="Goa" duration="2h 35m" stops={0} />
            <RouteLine from="BOM" to="BLR" fromLabel="Mumbai" toLabel="Bengaluru" duration="1h 40m" stops={1} animated />
            <RouteLine from="DEL" to="JAI" />
            <Row label="Barcodes"><Barcode value="TP-WF1" /><Barcode value="TP-WF2" /><Barcode value="TP-WF1" /></Row>
          </div>
        </Section>

        <Section id="art" title="Destination art" note="Eight moods. Pass interests to steer one, otherwise the city name picks. White text sits on top.">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {[
              ['Goa', ['beach']],
              ['Jaipur', ['history']],
              ['Manali', ['nature']],
              ['Mumbai', ['nightlife']],
              ['Delhi', []],
              ['Bengaluru', []],
              ['Udaipur', []],
              ['Tokyo', []],
              ['Dubai', []],
              ['Bali', []],
              ['Paris', []],
              ['Srinagar', []],
            ].map(([city, interests]) => (
              <DestinationArt key={city as string} city={city as string} interests={interests as string[]} className="h-44 rounded-lg">
                <div className="flex h-full flex-col justify-end p-4">
                  <p className="font-mono text-2xs uppercase tracking-wider text-white/80">20 to 24 Dec</p>
                  <p className="font-display text-2xl text-white">{city as string}</p>
                </div>
              </DestinationArt>
            ))}
          </div>
          <p className="mt-3 font-mono text-2xs uppercase tracking-wider text-fg-3">Moods: {DESTINATION_MOODS.join(', ')}</p>
        </Section>

        <Section id="budget" title="Budget ring">
          <div className="flex flex-wrap items-center gap-10">
            <BudgetRing
              currency="INR"
              total={60000}
              segments={[
                { label: 'Flights', value: 21400, tone: 'brand' },
                { label: 'Hotel', value: 24800, tone: 'sky' },
              ]}
            />
            <BudgetRing
              size={150}
              currency="INR"
              total={60000}
              segments={[
                { label: 'Flights', value: 31400, tone: 'brand' },
                { label: 'Hotel', value: 36800, tone: 'sky' },
              ]}
            />
            <BudgetRing size={120} currency="EUR" total={500} segments={[{ label: 'Flights', value: 180, tone: 'teal' }]} />
          </div>
        </Section>
      </PageContainer>
    </div>
  );
}
