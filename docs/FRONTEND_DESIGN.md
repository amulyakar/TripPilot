# TripPilot frontend — design brief and contract

The single source of truth for the rebuilt frontend. Five engineers build against it in parallel, so **exact
names, paths and props below are a contract**. If something here is wrong or missing, say so in your report; do not
silently diverge.

The previous frontend was deleted on purpose. Do not look for it, do not recreate it, and do not borrow its look.
This is a new product design.

*This is the brief as it was written before the build. Section 10, "As built", at the end lists where the result
differs from it and takes precedence.*

---

## 1. Concept: "the boarding pass, editorial"

TripPilot books your trip for you. The interface should feel like a **well-designed airline and travel magazine had a
child with a modern developer tool**: calm, confident, a little cinematic, and honest about what the machine is doing.

* **Voice:** plain, warm, specific. "Say where. We handle the rest." Never "Welcome to our platform".
* **Signature idea:** every booking is a **boarding pass**: a notched ticket with a perforation, mono labels, a route
  line, a barcode, and a rotated **SANDBOX** passport stamp. Everything else supports that object.
* **Second idea, trust made visible:** the pipeline is shown as it runs ("Step 4 of 8"), each fact carries a numbered
  source, and a "Verified by code" panel shows the checks. This is the product's real differentiator; design it
  like a feature, not a footnote.
* **Mood:** midnight blue, a sunset-coral to amber accent, paper-warm light theme, big serif numerals, generous space.
* **Not:** generic purple/blue "AI" gradients, stock glassmorphism everywhere, emoji as icons, dense admin-template
  tables, drop-shadowed everything.

### What the research said (web search, 2026)
* **Bento grids** are the dominant layout; **dark-first** is the norm but keep true black off large surfaces and re-test
  contrast per theme; use **glass only on overlays and navigation**; motion should be purposeful and honour
  `prefers-reduced-motion`; avoid heavy parallax (jank on phones). [Brucira](https://blog.brucira.com/top-ui-design-trends/),
  [Line25](https://line25.com/articles/web-design-trends-2026/), [DEV: what held up](https://dev.to/studiomeyer_io/web-design-trends-2026-what-actually-held-up-after-six-months-23p8)
* **Travel UX:** mobile-first booking flows; **show the total price early**, fees and policies easy to scan; speed is
  part of design; offline-friendly itineraries. [ColorWhistle](https://colorwhistle.com/travel-website-design-trends/),
  [G&Co](https://www.g-co.agency/insights/travel-ux-design-trends-elevating-travel-app-website-ux)
* **Itineraries:** a tab per day with a time-ordered timeline; **travel time as its own row**; make each day's arithmetic
  visible; **map pins tied to cards**; cluster by geography; show a **verification state per item** for AI-drafted plans.
  [VP0](https://vp0.com/blogs/travel-itinerary-planner-ai-ui-kit), [TripIt showcase](https://screensdesign.com/showcase/tripit-travel-planner)
* **Flight cards:** airline, departure and arrival, duration, stops and price are the hierarchy; "Cheapest" and "Best"
  badges; layover detail one tap away. [Kayak design spec](https://www.webdesignhot.com/design.md/kayak/),
  [JetBlue cards](https://goby-dog-mew2.squarespace.com/jetblue-flightcards)
* **Agent UIs:** show the plan first and tick steps off; counted progress ("7 of 12"), not a spinner; a vertical
  timeline with expandable tool cards (name, arguments, result); let the user approve, steer and stop.
  [Smashing: AI transparency](https://smashingmagazine.com/2026/05/practical-interface-patterns-ai-transparency/),
  [Agent UX patterns](https://pub.towardsai.net/designing-for-ai-agents-ux-patterns-713a0c926933)
* **Palette:** soft neutral base plus one or two warm accents (turquoise for confirmed, coral for attention, amber for
  deals); **serif headlines with a sans body** read premium. [Travel palettes](https://www.inspoai.io/blogs/travel-color-palette)

---

## 2. Tokens (already implemented: do not redefine)

Defined in `frontend/src/index.css` (CSS variables per theme) and `frontend/tailwind.config.js` (utilities).
`<html data-theme="dark|light">` switches theme; there are **no `dark:` variants**, the variables change instead.

| Token | Utility examples | Role |
|---|---|---|
| `bg`, `surface`, `surface-2`, `surface-3` | `bg-bg`, `bg-surface`, `bg-surface-2` | page, card, raised, pressed/inset |
| `line` | `border-line/15`, `ring-line/20` | all borders (always with alpha) |
| `fg`, `fg-2`, `fg-3` | `text-fg`, `text-fg-2`, `text-fg-3` | strong, body, muted |
| `brand`, `brand-2`, `brand-ink` | `bg-brand`, `text-brand-ink`, `bg-brand-gradient` | primary action, accents, text on brand |
| `teal` (confirmed), `sky` (info), `violet` (AI/model) | `text-teal`, `bg-teal/15` | semantic accents |
| `success`, `warning`, `danger` | `text-danger`, `bg-warning/15` | status |

Fonts: `font-display` (Fraunces, serif, for headings and big numerals), `font-sans` (Inter), `font-mono`
(JetBrains Mono, for codes, references, times, labels). Helpers: `.font-display-soft`, `.tabular`, `.text-gradient`,
`.glass` (overlays/nav only), `.grain` (paper noise; element must be `relative`), `.perforation`, `.hairline`.
Radii: `rounded-md` 12, `rounded-lg` 16 (cards), `rounded-xl` 24 (hero panels), `rounded-full` (pills).
Shadows: `shadow-card`, `shadow-pop`, `shadow-glow` (primary CTA only), `shadow-inset`.
Motion: `ease-soft`, 150 to 250 ms for state changes, springs only for layout; stagger lists by 40 ms; every animation
respects `prefers-reduced-motion` (use `useReducedMotion` from `motion/react`).

**Type scale:** 11 (labels, mono caps, tracking-wide) / 13 (meta) / 14 (UI) / 16 (body) / 18 / 20 / 24 / 32 / 44 / 64 (hero).
Big numbers (prices, totals, times) are `font-display` or `font-mono` with `.tabular`. Body line-height 1.5; headings 1.1 to 1.2.
Spacing on a 4 px grid; page gutter 16 (mobile) / 32 (desktop); max content width 1280.

**Contrast:** every text/background pair must be at least 4.5:1 (3:1 for large text and UI borders) in **both** themes.
The foundation engineer verifies the tokens with a script and may adjust token values in `index.css` to fix a failure;
tell the others in the report.

---

## 3. Signature components (foundation engineer builds, everyone uses)

Located in `src/ui/travel/`.

* **`Ticket`**: a boarding-pass surface. Notches cut into both sides (CSS mask, so it works on any background), a
  `perforation` divider at a configurable position, paper `grain`, optional `stamp`. Layout slots: `main` and `stub`
  (stub sits right on desktop, below on mobile). Props: `{ main, stub?, tone?: 'default'|'brand'|'teal', stamp?: ReactNode, className }`.
* **`Stamp`**: a rotated passport stamp: double border, mono caps, slight ink-bleed look (`mix-blend`/opacity), e.g.
  `<Stamp>SANDBOX · TEST BOOKING</Stamp>`. Props `{ children, tone?: 'brand'|'teal'|'danger', rotate?: number }`.
* **`RouteLine`**: origin code, dotted path with a plane that can animate along it (`animated` prop, respects
  reduced motion), destination code, with duration and stops under the line. Props
  `{ from: string; to: string; duration?: string; stops?: number; fromLabel?; toLabel?; animated? }`.
* **`Barcode`**: decorative barcode from a string seed (deterministic bars). Props `{ value: string; className }`.
* **`DestinationArt`**: generative cover art for a city: layered radial gradients + grain + a giant serif city
  name as watermark; mood chosen from `interests` (beach to coast, history to heritage, nature to forest,
  nightlife to neon, else a hash of the name) from a curated set of 8 palettes (all pass contrast for overlaid white
  text). Props `{ city: string; interests?: string[]; className; children? }` (children render on top).
  Pure CSS/SVG, deterministic, no network images.
* **`BudgetRing`**: donut/segmented ring (SVG) for flights, hotel, remaining; centre shows remaining in
  `font-display`. Props `{ segments: {label,value,tone}[]; total: number; currency: string; size? }`.

---

## 4. UI primitives API (`src/ui/index.ts` barrel; import as `import { Button } from '@/ui'`)

Built on Radix UI (already installed) with `class-variance-authority`, `clsx`, `tailwind-merge`, `motion/react`.
All are accessible by default (focus-visible rings, labels, keyboard), forward `className`, and accept `ref`.

```ts
// Layout & surfaces
Card({ variant?: 'default'|'glass'|'flat'|'brand', interactive?: boolean, className })
CardHeader, CardTitle, CardDescription, CardContent, CardFooter
Separator({ orientation? })
Skeleton({ className })           // shimmer; honours reduced motion
Spinner({ size? })

// Actions
Button({ variant?: 'primary'|'secondary'|'outline'|'ghost'|'danger'|'link',
         size?: 'sm'|'md'|'lg'|'icon', loading?: boolean, leftIcon?, rightIcon?, asChild? })
//   'primary' = brand gradient + brand-ink text + shadow-glow on hover. One per view.
Chip({ selected?: boolean, onSelectedChange?: (v:boolean)=>void, icon?, children })     // selectable pill (interests)
SegmentedControl<T>({ value: T, onValueChange: (v:T)=>void, options: {value:T,label:ReactNode,icon?}[], 'aria-label' })

// Forms
Field({ label, hint?, error?, htmlFor?, children })    // label + control + message, wires aria-describedby
Input({ leftIcon?, rightSlot?, invalid? , ...input })
Textarea({ invalid?, ...textarea })
Select({ value, onValueChange, options: {value:string,label:ReactNode,icon?}[], placeholder?, 'aria-label'? })
Switch({ checked, onCheckedChange, 'aria-label'? })
Slider({ value: number[], onValueChange, min, max, step })
NumberStepper({ value, onValueChange, min, max, label, unit? })          // - 2 +, keyboard
DateRangePicker({ value: { from?: string; to?: string }, onChange, minDate?: string, maxNights?: number,
                  placeholder? })      // ISO strings 'YYYY-MM-DD'; popover + react-day-picker; shows "20 Dec to 24 Dec, 4 nights"

// Overlays
Dialog, DialogTrigger, DialogContent({ size?: 'sm'|'md'|'lg' }), DialogHeader, DialogTitle, DialogDescription, DialogFooter, DialogClose
Popover, PopoverTrigger, PopoverContent
Tooltip({ content, children, side? });  TooltipProvider
DropdownMenu, DropdownMenuTrigger, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator
Toaster();  toast.success|error|info|message(...)         // sonner, themed

// Navigation & data display
Tabs, TabsList, TabsTrigger, TabsContent          // animated active indicator via layoutId
Badge({ tone?: 'neutral'|'brand'|'success'|'warning'|'danger'|'info'|'violet', variant?: 'soft'|'solid'|'outline', dot?: boolean, icon? })
Avatar({ name: string, src?: string, size? })     // initials fallback, deterministic colour
Progress({ value: number, tone?, indeterminate? })
Kbd({ children })
EmptyState({ icon, title, description?, action? })
ErrorState({ error: unknown, onRetry? })          // friendly copy; never a raw stack
```

`src/ui/brand/`: `Logo({ size?, withWordmark? })` (a small SVG mark: a paper plane crossing a horizon arc, drawn
in code; wordmark "TripPilot" in Fraunces), `ThemeToggle()`, `useTheme(): { theme, resolved, setTheme }`
(`'system'|'dark'|'light'`, persisted in `localStorage` inside try/catch, applies `data-theme` on `<html>`, no flash:
an inline script in `index.html` sets it before first paint).

`src/lib/`: `cn(...)`, `format.ts`:
`formatMoney(amount, currency, opts?)` (en-IN grouping for INR, `Intl.NumberFormat`, no decimals unless needed),
`formatDate(iso, 'short'|'long'|'weekday')`, `formatDateRange(fromISO, toISO)`, `formatClock('2026-12-20T06:15')` (local, no
timezone shifting: parse the string, do not `new Date()` it), `formatDuration(minutes)` ("2h 35m"), `formatRelative(iso)`,
`compactNumber(n)`, `initials(name)`, `firstName(name)`, `pluralize(n, 'night')`. `src/lib/destinations.ts`: the
curated city list `POPULAR_CITIES` with `{ city, country, note }` used for suggestions.

App shell (`src/app/`): `AppProviders` (QueryClient, AuthProvider, TooltipProvider, Toaster, theme), `AppShell`
(sidebar on desktop, icon rail on tablet, bottom tab bar on mobile; top bar with page title slot, command
palette trigger, theme toggle, user menu), `PageHeader({ title, subtitle?, actions?, eyebrow? })`,
`PageContainer({ children, width?: 'default'|'wide'|'narrow' })`, `ProtectedRoute`, `CommandPalette` (cmdk,
Ctrl or Cmd + K: go to pages, "Plan Delhi to Goa", toggle theme, sign out), `router.tsx`, `ErrorBoundary`.

---

## 5. Architecture, routes and ownership

```
frontend/src/
  main.tsx, index.css(done)        foundation
  app/                             foundation  (providers, shell, router, ProtectedRoute, CommandPalette, ErrorBoundary)
  ui/                              foundation  (primitives, ui/travel, ui/brand)
  lib/                             foundation  (cn, format, destinations)
  api/ auth/ hooks/ test/          KEPT data layer (see section 7)
  pages/LoginPage.tsx RegisterPage.tsx NotFoundPage.tsx        foundation
  pages/PlanPage.tsx                       + features/plan/**                 PLAN engineer
  pages/TripPage.tsx                       + features/trip/live/**            TRIP-LIVE engineer
  features/trip/results/**  (TripResults)                                      TRIP-RESULTS engineer
  pages/TripsPage.tsx AgentsPage.tsx AnalyticsPage.tsx SettingsPage.tsx AdminPage.tsx
                                           + features/{trips,agents,insights,settings,admin}/**   LIBRARY engineer
```

| Route | Page | Notes |
|---|---|---|
| `/login`, `/register` | LoginPage, RegisterPage | public |
| `/` | PlanPage | the home screen: compose a trip |
| `/trips` | TripsPage | history |
| `/trips/:id` | TripPage | live run, then results |
| `/how-it-works` | AgentsPage | pipeline, models, guarantees |
| `/insights` | AnalyticsPage | charts |
| `/settings` | SettingsPage | profile, password, theme, system status |
| `/admin` | AdminPage | role = admin only |
| `*` | NotFoundPage | |
| redirects | `/workflows/:id` to `/trips/:id`, `/history` to `/trips`, `/agents` to `/how-it-works`, `/analytics` to `/insights` | |

Pages are **default exports** and **lazy-loaded** by `router.tsx` (`React.lazy`), with a skeleton fallback. The foundation
engineer creates a **stub** for every page it does not own (a simple "coming soon" `PageHeader`) so the app always
compiles; each owner **replaces its own files** and may not edit another owner's files. Shared-file changes (`ui/`,
`lib/`, `app/`) go through the foundation engineer: if you need a primitive that does not exist, build it **inside
your own feature folder** and mention it in the report.

`TripResults` contract (TRIP-RESULTS engineer exports, TRIP-LIVE engineer renders), file
`src/features/trip/results/TripResults.tsx`:
```ts
export interface TripResultsProps {
  workflow: Workflow;           // from '@/api/types'
  tasks: WorkflowTask[];        // from '@/api/types'
  onRerun?: () => void;
  rerunning?: boolean;
}
export default function TripResults(props: TripResultsProps): JSX.Element
```
The foundation engineer creates that file as a stub returning `null`.

---

## 6. Page specifications

### 6.1 Plan (`/`): the compose screen
* **Hero:** serif display "Where to next, {firstName}?" (64 px desktop), one line of sub-copy, `DestinationArt`-like
  horizon background (`bg-horizon`), subtle floating plane motion (reduced-motion safe).
* **Composer card** (glass, large, centred, max 960): a row of fields that reads like a search bar on desktop and
  stacks on mobile: **From** and **To** (with a swap button), **Dates** (`DateRangePicker`, min today, max 21
  nights), **Travellers** (`NumberStepper` in a popover, 1 to 9), **Budget** (currency `Select` INR/USD/EUR/GBP + amount
  `Input` with thousands separators; a live hint "about INR 3,333 a day" once dates exist). Below: **interest chips**
  (Beaches, Food, History, Museums, Nature, Adventure, Shopping, Nightlife, Temples, Family) with icons. Primary button
  **"Plan my trip"**; secondary text button "Describe it in your own words" toggling a textarea mode (max 8,000 chars,
  character counter); a small "Try Delhi to Goa" link that fills everything (dates 21 days out, 4 nights, 2 travellers, INR 60,000).
* City fields are comboboxes with `POPULAR_CITIES` suggestions and free typing allowed.
* Validation inline and kind ("Return must be after departure"), never blocking typing; the guard's 400 message shows
  inline in a calm danger callout. Submit through `useCreateWorkflow` using `composeTripRequest` from `@/api/travel`
  (the exact sentence format is the backend contract), then navigate to `/trips/{id}`.
* **Below the fold (bento):** "Popular routes" (4 `DestinationArt` cards that prefill: Delhi to Goa, Mumbai to
  Bengaluru, Delhi to Jaipur, Mumbai to Goa), "Your recent trips" (up to 4, from `useWorkflows`), a three-step "How it works" strip, and a
  trust strip: "Test bookings, no money moves", "Every price cited", "Checked by code".

### 6.2 Trip (`/trips/:id`): the star
Two phases on one page, with a smooth hand-over.

**Live phase (while `pending`/`running`)**: TRIP-LIVE engineer.
* Header: route + dates + travellers + budget as a calm summary, status badge, **Stop** (cancel) button.
* **Agent timeline** (vertical, the hero): the 8 steps in order with icon, name, one-line purpose and live state
  (pending, running with a soft pulse and elapsed time, done with a check and duration, warning, failed, skipped), parallel
  steps (flights, hotels, places) grouped visibly side by side under a "In parallel" bracket, an animated progress line, a counted
  header "Step 4 of 8 · 0:37", and a running token counter. Each step expands to show what it found (counts,
  warnings, the tool calls it made, for booking the idempotency note) from the task result. Use `useWorkflowStream`
  for live state and fall back to the polled record.
* **Event log** drawer/panel (collapsible, mono, newest first).
* **Approval**: when a `book_trip` approval is pending, a `Dialog` (cannot be dismissed by accident) summarising flight,
  hotel, total and the SANDBOX note, with Approve and Deny; countdown to auto-deny.
* An "Itinerary preview builds here" skeleton on the right that fills in as steps finish (intake shows the route
  and dates immediately; flights and hotels appear as soon as those steps complete) so the page is never empty.

**Results phase (finished)**: TRIP-RESULTS engineer's `TripResults`.
* **Hero**: `DestinationArt` banner with route, dates, travellers, budget, a status line ("Planned and booked in the
  sandbox") and actions: **Download PDF** (`/api/workflows/{id}/report.pdf` via an authenticated fetch, since the
  endpoint needs the bearer token), **Plan again** (rerun), **Share/copy summary** (copies a text summary).
* **Bento grid:**
  1. **Flights**: outbound and return as `Ticket`-style cards (airline, flight number, `RouteLine`, times, duration, stops, price
     per person and total), "Cheapest"/"Best" badges, the other options in a collapsible "Other flights" list, link to the Google Flights source.
  2. **Hotel**: image (or `DestinationArt` fallback), name, stars, rating, board, refundable, total and per night, map link; other options collapsed.
  3. **Budget**: `BudgetRing` + a legend (flights, hotel, remaining, daily allowance) and the plain sentence that the
     allowance "is what is left, not a price estimate". Over budget turns the ring danger and says by how much.
  4. **Map**: Leaflet with CARTO tiles that follow the theme, numbered pins by day, a distinct hotel pin, polylines per day,
     fit-to-bounds, attribution visible; selecting a day highlights its pins; clicking a pin scrolls to its card.
  5. **Day by day**: tabs, one per day (with a weather chip), each a time-ordered timeline (transit, morning, afternoon, evening) with slot icons,
     place chips linking to OpenStreetMap, flight and hotel rows, "free time" rows, and a per-day mini-summary.
  6. **Weather strip**: temp range per day, an honest "typical conditions from last year" label when `is_forecast` is false; rain chance only when not null.
  7. **Bookings**: the **boarding pass** (flight, both directions) and a **hotel voucher** ticket with confirmation, a **SANDBOX**
     `Stamp`, "Test booking, no money moved", provider references in mono with copy buttons, per-leg `skipped`/`failed` states with the reason, and
     an honest note that the sandbox flight is a stand-in for the planned fare and that Duffel amounts are in EUR.
  8. **Trust panel**: "Verified by code": the seven checks as a checklist with check icons (from the verification task's
     `data.checks`), a count of cited sources, warnings grouped and plainly worded, and a "How this was checked" popover. The review text is shown.
  9. **Full report**: collapsible rendered Markdown of `workflow.final_answer` (react-markdown + remark-gfm, tables styled), with `[201]`
     citations turned into numbered chips that scroll to the matching source, and a **Sources** list (number, title, host, external link).
* Handle every degraded case: `flight` or `hotel` null, empty lists, weather probability null, no booking payload, partial booking, failed workflow
  (show the reason and a Retry), cancelled and interrupted runs.

### 6.3 Trips (`/trips`)
Search box, status filter chips (All, Completed, Needs attention, Failed), sort, and a **grid of trip cards** (`DestinationArt` header with
route and dates, budget, status badge, small booking badges, relative time), pagination from `useWorkflows`
(`limit/skip/total`), skeletons, and an `EmptyState` with a "Plan a trip" action. Cards link to `/trips/:id`; a card menu offers Rerun and Download PDF.

### 6.4 How it works (`/how-it-works`): built for the presentation
A visual of the **8-step pipeline** as a diagram (flowing dotted connectors, parallel branch), each node a card (role, "AI model"
or "Plain code" badge, what it reads and returns); a "Where AI is used, and where it is not" section; the **safety guarantees** (sandbox
lock, one booking per leg, budget gate, verified by code) as illustrated cards; **live model health** from `useAgents` (circuit-breaker state, tokens remaining per model, with
honest empty and error states). The intake to response flow animates once on scroll into view (reduced-motion safe).

### 6.5 Insights (`/insights`)
KPI cards (trips, success rate, mean plan time, tokens, notional cost labelled clearly as notional), area chart (trips per day), donut (status), bar
(model distribution), and a token-spend chart, all Recharts themed from the CSS variables, with accessible
summaries (a visually-hidden table or `aria-label`s), skeletons and empty states.

### 6.6 Settings (`/settings`)
Profile card, change-password form (validation, success toast), **theme** (system/dark/light segmented), and a **System status** card from
`/health/ready` (providers configured as booleans, workflow mode, sandbox-only and auto-book, booking available), explaining each in plain words.

### 6.7 Admin (`/admin`)
Users table (search, role and active toggles with confirm), audit log (event filter, mono timestamps), health summary. Dense but calm. Admin only.

### 6.8 Login and Register
Split layout: left is brand art (`bg-horizon`, big serif line, a slowly drifting `RouteLine`), right is the form. Clear errors, show/hide password, password strength hint on register,
loading state. In **dev mode only** (`import.meta.env.DEV`), a small "Use the demo account" button fills `demo@trippilot.app` / `AgentFlowDemo2026`.

---

## 7. The kept data layer (read it, do not rewrite it)

These files are the **contract with the backend**; they were kept because they are not UI. Read them before you build.

* `src/api/client.ts`: axios instance, in-memory access token, one shared refresh on 401, `errorMessage(error)`.
* `src/api/hooks.ts`: `keys`, `useWorkflows(limit, skip, status)`, `useWorkflow(id)`, `useAnalytics()`, `useAgents()`, `useApprovals(id, enabled)`,
  `useCreateWorkflow()`, `useCancelWorkflow(id)`, `useRerunWorkflow()`, `useDecideApproval(id)`, `useAdminUsers()`, `useAdminAudit(event)`,
  `useAdminHealth()`, `useUpdateUser()`.
* `src/api/types.ts`: `User`, `Workflow`, `WorkflowTask`, `WorkflowDetail`, `WorkflowPage`, `StreamEvent`, `AgentInfo`, `ModelHealth`,
  `AnalyticsSummary`, `ApprovalRequest`, `AuditEntry`, `AdminHealth`, `AgentName`, ...
* `src/api/travel.ts`: `ItineraryData`, `BookingData`, `FlightLeg`, `HotelOption`, `Place`, `WeatherDay`, `Budget`, `ItineraryDay`, `findItinerary(tasks)`,
  `findBooking(tasks)`, `composeTripRequest(fields)`, `parseTripRequest(text)`, date helpers.
* `src/auth/AuthContext.tsx`: `AuthProvider`, `useAuth()` (`user`, `login`, `register`, `logout`, `loading`).
* `src/hooks/useWorkflowStream.ts`: `useWorkflowStream(id, enabled)` returns live task state, events, totals, finished status.
* `src/test/`: MSW server and fixtures (`server.ts`, `trip.ts`, `fixtures/sample_itinerary.json`, `sample_booking.json`), `setup.ts`, `utils.tsx` (`renderApp`).

Backend facts the UI must respect (details in `docs/PROJECT_REFERENCE.md` section 13): the booking task always returns `status: success` and the
outcome is `data.status`; `flight` or `hotel` can be `null`; weather `precipitation_probability` can be `null`; Duffel amounts are **EUR**;
the sandbox hotel confirmation code is the literal text `test`; approvals are discovered by polling `useApprovals`; times are local ISO strings
(do not run them through `new Date()` and a timezone).

---

## 8. Quality bar (non-negotiable)

1. **Looks designed.** Consistent spacing, one clear focal point per view, real hierarchy, no orphaned controls, no unstyled browser defaults, no
   layout shift. If it looks like a template, redo it.
2. **Both themes**, always. Check every view in dark and light.
3. **Responsive:** 390 px (phone), 768 px (tablet), 1440 px (desktop). No horizontal scroll at any of them. Touch targets at least 44 px.
4. **Accessible:** semantic landmarks and headings, labelled controls, visible focus, keyboard-operable everything, `aria-live` for progress,
   colour is never the only signal, `prefers-reduced-motion` honoured, contrast at least AA.
5. **States:** every data view has loading (skeleton), empty, error (with retry) and degraded states, designed, not defaulted.
6. **Fast:** lazy-load routes and heavy libraries (map, charts); no layout thrash; no images without dimensions.
7. **Honest copy:** short, specific, no hype. Sandbox is stated plainly wherever a booking appears.
8. **Typed and tested:** `npx tsc -b` clean; Vitest tests for your components and behaviours (render, interaction, degraded states); no
   `any` without a comment; no console errors.
9. **Visual QA is part of the job.** Use Playwright (already installed, Chromium present) to screenshot your pages at 1440 and 390, in both themes,
   **look at the images**, and fix what is wrong. Delete throwaway scripts afterwards.

## 9. Working rules

* Windows, PowerShell. Frontend folder: `D:\Autonomous-Travel-Planner\frontend`. The Vite dev server is already running at `http://localhost:5173`
  (HMR) with the backend at `127.0.0.1:8000` (proxy). **Do not start, stop or restart servers, and do not run `npm install` or `npm uninstall`**
  (dependencies are installed; another engineer may be working at the same time and installs corrupt `node_modules`). If you need a package that is
  missing, build without it and say so in the report.
* Libraries available: react 19, react-router-dom 7, @tanstack/react-query 5, axios, lucide-react, motion (import from `motion/react`), Radix
  (dialog, tabs, tooltip, popover, dropdown-menu, select, switch, slider), class-variance-authority, clsx, tailwind-merge, react-day-picker 10, date-fns,
  sonner, cmdk, leaflet + react-leaflet 5, recharts 3, react-markdown 10 + remark-gfm, and Fraunces/Inter/JetBrains Mono variable fonts
  (`@fontsource-variable/*`).
* **Live trips cost real API quota.** The login is `demo@trippilot.app` / `AgentFlowDemo2026`. The History already holds finished trips you can open. Build
  against fixtures (`src/test/fixtures`) and those trips. If you must start one, use only Delhi to Goa, 20 to 24 Dec 2026, or Mumbai to Bengaluru, 26 to
  29 Dec 2026 (their flight prices are cached); never another route. Start at most one yourself.
* Edit only files you own (section 5). Do not commit. Never print or write any secret. Do not read the backup zip.
* Report back: files created, what you verified and how (commands and results), screenshots you reviewed and what you fixed, anything unfinished, and
  any contract change you need.

---

## 10. As built: where the build differs from this brief

Written after the frontend was built. **Where this section and an earlier one disagree, this section is right.** The
brief above is kept as written so that the reasoning stays visible; sections 5 (ownership) and 9 (working rules) were
for the build and are historical. A developer guide to what exists now is [FRONTEND.md](FRONTEND.md).

1. **Map tiles are OpenStreetMap, not CARTO** (section 6.2, item 4). CARTO's public tile URLs now answer every request
   with an "API KEY REQUIRED" watermark tile, so they cannot be the default. The default is OpenStreetMap's keyless
   standard tiles, **darkened in the dark theme** with a CSS filter on the tile pane (the pins are not filtered).
   Attribution stays visible. Setting `VITE_MAP_TILES_DARK` and `VITE_MAP_TILES_LIGHT` to keyed tile URL templates
   brings a CARTO look back with no code change (`features/trip/results/sections/tiles.ts`).
2. **Form-control borders use `--control-line`** (section 2 says all borders are `border-line/15`). The border is what
   identifies an input, a select, a date field, a switch or a slider track, so it has to reach 3:1 against the page: about
   70% of the line colour in both themes (`src/ui/ui.css`). Card borders stay at 10 to 20%.
3. **The light-theme token values changed in the contrast audit** (section 2). The values in `src/index.css` are the
   audited ones: the light theme's `--brand` is a deeper terracotta than the dark theme's coral so that white text on it
   and brand-coloured text on tints both reach AA, and its `warning`, `danger`, `success`, `teal`, `sky` and `violet`
   are likewise deeper than their dark-theme counterparts. Token names and roles did not change.
4. **The backend contract changed, and the data layer is no longer "kept as is"** (section 7). The backend now stores
   travel, not engine detail, and the HTTP API lost `GET /api/agents` and everything about tokens, models and cost.
   Newer endpoints are used through hooks that live in their own feature folder and parse defensively:
   `GET /api/destinations` (the city suggestions and popular routes; `POPULAR_CITIES` is the fallback),
   `GET/DELETE /api/auth/sessions` and `POST /api/auth/sessions/revoke-others` (the signed-in devices card),
   `GET/PATCH /api/auth/me` (travel profile, which prefills the composer), the travel-shaped `GET /api/analytics/summary`
   and `GET /api/admin/health`. `useAgents`, `useAnalytics` and `useAdminHealth` in `src/api/hooks.ts`, and the types
   behind them in `src/api/types.ts`, describe the old responses and are unused.
5. **Copy rule: no AI, model, token or agent wording on screen.** The product never talks about how it is computed.
   Consequences against the brief: the `violet (AI/model)` role is just an accent now; the live view has no token
   counter; the "AI model" or "Plain code" badges and the "Where AI is used, and where it is not" section of section 6.4
   do not exist; there is no live model health (section 6.4) and no tokens, cost or model distribution (section 6.5).
   Unit tests on the Plan, trip, How it works, Insights, Settings and Admin views fail if such words appear.
6. **How it works** (6.4) shows the pipeline diagram, a strip of the five partners (with whether each key is set up,
   from `/health/ready`) and the safety guarantees including the seven checks. **Insights** (6.5) is the traveller's own
   analytics: KPIs, trips per day, how trips ended, top destinations, popular routes, interests, and budgeted against
   planned spend, with no engine numbers. **Settings** (6.6) gained the travel profile (home city, currency, interests,
   travellers, budget) and the signed-in devices card, and its system status no longer shows a workflow mode. **Admin**
   (6.7) shows travel counts (users, devices signed in, trips, bookings, audit entries, blocked requests).
7. **Dev-only routes** exist when `import.meta.env.DEV`: `/_design` (every primitive and signature component),
   `/_dev/results` (the results view over fixtures) and `/_dev/live` (a scripted live run). The login screen also shows a
   "Use the demo account" button only in development.
8. **Tests.** Unit and component tests are Vitest with MSW; end-to-end tests are Playwright against two backends (one
   with auto-book on, one with it off so a run stays live until a person acts) with the model and providers faked.
