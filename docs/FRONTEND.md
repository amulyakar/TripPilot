# TripPilot frontend: developer guide

For whoever works on `frontend/` next. It explains how the code is laid out, how data gets from the API to a screen,
how the design system works, how to add a page, and how to run and test it. The design brief and the as-built
deviations are in [FRONTEND_DESIGN.md](FRONTEND_DESIGN.md); the endpoints and payloads are in
[PROJECT_REFERENCE.md](PROJECT_REFERENCE.md) section 13.

**Stack:** React 19, TypeScript 5.7 (strict), Vite 6, Tailwind CSS 3, React Router 7, TanStack Query 5, axios, Motion,
Radix UI primitives, Recharts, Leaflet, react-markdown. Exact installed versions are in PROJECT_REFERENCE.md section
4.2. The package is named `agentflow-ui` in `package.json` (a leftover of the engine's name); the product is TripPilot.

---

## 1. Run it

You need Node 20 or newer (24 was used) and the backend running (`.\scripts\start.ps1` starts both, or see
[SETUP.md](SETUP.md)).

```powershell
cd frontend
npm install
npm run dev          # http://localhost:5173
```

The dev server **proxies `/api` and `/health`** to `http://127.0.0.1:8000`, so the browser sees one origin: no CORS
preflight, and the httpOnly refresh cookie is an ordinary same-origin cookie. Point the proxy elsewhere with
`VITE_API_TARGET`.

| Script | What it does |
|---|---|
| `npm run dev` | Vite dev server with hot reload |
| `npm run build` | `tsc -b` (typecheck), then `vite build` into `dist/` |
| `npm run preview` | serve the built `dist/` |
| `npm test` | Vitest, once |
| `npm run test:watch` | Vitest in watch mode |
| `npm run test:e2e` | Playwright, against real backends with faked providers (section 7) |

Optional build-time variables: `VITE_API_TARGET` (proxy target), and `VITE_MAP_TILES_DARK` and `VITE_MAP_TILES_LIGHT`
(a tile URL template each, to replace the default OpenStreetMap tiles; see section 5).

**If a styling change does not appear, restart the dev server.** A Vite dev server that started before
`tailwind.config.js` changed can keep serving CSS generated from the old config, so a new token utility renders
unstyled until the server is restarted.

---

## 2. Folder map

```
frontend/
  index.html                  sets data-theme before first paint (no flash), loads src/main.tsx
  vite.config.ts              the "@" alias, the dev proxy, manual chunks, the Vitest config
  tailwind.config.js          design tokens as Tailwind utilities
  playwright.config.ts        two backends + two Vite servers for the end-to-end suite
  e2e/                        Playwright specs and support (api helpers, checks, fixtures, stacks)
  public/favicon.svg
  src/
    main.tsx                  fonts, css, providers, router
    index.css                 design tokens: CSS variables per theme (dark default, light)
    app/                      the shell around every page
      AppProviders.tsx          QueryClient, AuthProvider, TooltipProvider, Toaster
      AppShell.tsx              sidebar (desktop), icon rail (tablet), bottom tab bar (phone), top bar
      AuthLayout.tsx            the split layout of login and register
      CommandPalette.tsx        Ctrl or Cmd + K
      ProtectedRoute.tsx        ProtectedRoute, AdminRoute, Splash
      ErrorBoundary.tsx         the app-level boundary and the route error element
      PageHeader.tsx            PageHeader and PageContainer
      TopBarTitle.tsx           lets a page set the top bar title
      nav.ts                    the navigation items (one list drives the sidebar, tab bar and palette)
      router.tsx                every route; pages are lazy
      dev/DesignPage.tsx        /_design, the UI kit's kitchen sink (dev only)
    pages/                    one thin file per route (default export)
    features/                 the screens' real code, one folder per area
      plan/                     the composer (cities, dates, travellers, budget, travel style), suggestions, popular routes, recent trips, profile defaults
      trip/live/                the live run: timeline, steps, event log, approval dialog, itinerary preview
      trip/results/             the finished trip: sections/, model/ (pure view-models), parts/
      trip/review/              plan first, book on demand: review bar, change flight / hotel dialogs, regenerate, book (confirm, progress)
      trips/                    history: cards, filters, sorting, PDF download
      agents/                   "How it works": pipeline diagram, partners, guarantees
      insights/                 charts and KPIs over the analytics summary
      settings/                 profile, travel defaults, devices, password, theme, system status
      admin/                    health strip, users table, audit log
    ui/                       the UI kit (section 5)
      travel/                   Ticket, Stamp, RouteLine, Barcode, DestinationArt, BudgetRing
      brand/                    Logo, ThemeToggle, useTheme
    lib/                      cn, format (money, dates, durations), destinations (fallback city list), useMediaQuery
    api/                      client.ts, hooks.ts, types.ts, travel.ts: the contract with the backend
    auth/AuthContext.tsx      the session in the browser
    hooks/useWorkflowStream.ts  the SSE reader
    test/                     MSW server, fixtures, renderApp helper, test setup
```

Routes (`app/router.tsx`): `/login` and `/register` (outside the shell); inside the shell and behind sign-in: `/` Plan,
`/trips`, `/trips/:id`, `/how-it-works`, `/insights`, `/settings`, and `/admin` (behind `AdminRoute`); the old addresses
`/workflows/:id`, `/history`, `/agents` and `/analytics` redirect to the new ones; `*` is the not-found page.

---

## 3. How data flows from `api/` to a page

The layers, from the network up:

1. **`api/client.ts`** is the one axios instance. It keeps the **access token in a module variable** (never in
   `localStorage` or a readable cookie) and adds it to each request. A 401 triggers **one** refresh through the httpOnly
   cookie and a retry; concurrent 401s share that single in-flight refresh, which matters because refresh tokens rotate
   and the server treats a token presented twice as theft (it revokes the device's session). `errorMessage` and
   `errorMessageAsync` (which can also read a Blob error body, as a failed PDF download returns) turn failures into text a
   person can read.
2. **`auth/AuthContext.tsx`** rebuilds the session on load (a silent refresh, then `GET /api/auth/me`) and exposes
   `useAuth()`: `user`, `loading`, `login`, `register`, `logout`. Logging in or out clears the query cache, so the next
   person never sees the previous one's data.
3. **`api/hooks.ts`** holds TanStack Query hooks for the original endpoints: `useWorkflows`, `useWorkflow` (optionally
   polled every 5 s while a run is live, as the safety net for the stream), `useApprovals` (polled every 2 s), the
   workflow mutations (`useCreateWorkflow`, `useCancelWorkflow`, `useRerunWorkflow`, `useDecideApproval`) and the admin
   users and audit hooks. `keys` is the query-key factory.
4. **Feature-owned hooks** cover the newer endpoints, each next to the screen that uses it, with its own types and a
   tolerant reader that never throws (a missing list becomes an empty one):
   `features/plan/destinations.ts` (`GET /api/destinations`, debounced, with `POPULAR_CITIES` as the fallback),
   `features/plan/profile.ts` (profile defaults from `GET /api/auth/me`), `features/settings/account.ts` (sessions and
   `PATCH /api/auth/me`), `features/settings/useReadiness.ts` (`/health/ready`), `features/insights/insights.ts`
   (`GET /api/analytics/summary`), `features/admin/admin.ts` (`GET /api/admin/health` and the audit event labels).
5. **`hooks/useWorkflowStream.ts`** reads the SSE stream with `fetch` and a stream reader (not `EventSource`, which cannot
   send an `Authorization` header). It buffers bytes and parses only whole frames, because a frame can arrive split
   across chunks.
6. **`api/travel.ts`** types the `result.data` payloads (`ItineraryData`, `BookingData`, `FlightLeg`, `HotelOption`,
   `Place`, `WeatherDay`, `Budget`) and has the helpers `findItinerary(tasks)`, `findBooking(tasks)`,
   `composeTripRequest(fields)` (the exact sentence format is the backend contract) and `parseTripRequest(text)`, plus
   date helpers.
7. **Pure view-models** turn payloads into what a component draws, with no React and no network, so they are tested
   without rendering: `features/trip/live/model.ts`, `features/trip/results/model/*` (`buildTripView` and one module per
   section), `features/trips/tripModel.ts`, `features/insights/insightsModel.ts`, `features/plan/tripForm.ts`.
8. **Pages** (`src/pages/*`) are thin: a `PageContainer`, a `PageHeader`, and one feature view. The feature owns the
   components.

**Walk-through: the trip page.** `pages/TripPage.tsx` calls `useTripRun(id)` (`features/trip/live/useTripRun.ts`). That
hook runs `useWorkflow` (the stored record, polled slowly while live, and refetched at once whenever the stream reports a
step finishing), `useWorkflowStream` (the instant events) and `useApprovals`, and `buildRun` merges the record and the
stream into one view: a step takes whichever source is further along, and its result comes from the record. `TripScreen`
then draws the live view while the status is active, and hands over to `TripResults`
(`features/trip/results/TripResults.tsx`, which takes `{ workflow, tasks, onRerun, rerunning }`) when it finishes.
Reopening a finished trip works the same way: the backend replays synthesised events, and the record has the results.

**Things the UI must respect** (the backend contract, see PROJECT_REFERENCE.md section 13.5):
* The booking task always returns `status: "success"`; the real outcome is `data.status` (`booked`, `partial`, `skipped`,
  `failed`).
* `flight` or `hotel` can be `null`; weather `precipitation_probability` can be `null`; a step that has not started has no
  task, and a running one has no `result`.
* Duffel amounts are in **EUR** whatever the trip's currency; the sandbox hotel confirmation code is the literal `test`.
* Times are local ISO strings (`2026-12-20T06:15`). Do not run them through `new Date()` and a time zone; use
  `formatClock` and friends in `lib/format.ts`.
* Pending approvals are discovered by polling, not by an event.
* The server never sends tokens, models or cost (`totals` is `{}`, `claims` is `[]`).
* Parse defensively. A response that is not the shape you expect should become an empty state, not an exception.

**Known loose ends.** `api/hooks.ts` still contains `useAgents`, `useAnalytics` and `useAdminHealth`, and `api/types.ts`
still contains the types behind them (`AgentInfo`, `ModelHealth`, `AgentsResponse`, `AnalyticsSummary`, `AdminHealth`).
They describe responses the backend no longer sends and nothing uses them; delete them when convenient. The live view's
booking details show the identifiers `book_flight` and `book_hotel` (`features/trip/live/extract.ts`).

---

## 4. Routing and the shell

* Every page is `React.lazy`, with `PageSkeleton` as the fallback. The map and the charts are also split into their own
  chunks (`vite.config.ts` `manualChunks`: `react`, `query`, `motion`, `map`, `charts`), so the first paint carries only
  the shell.
* `AppShell` is the layout of every signed-in page. `nav.ts` is the single list of navigation items; `navFor(role)` hides
  the admin item from non-admins, and the sidebar, the phone tab bar and the command palette all read it.
* `ProtectedRoute` sends a signed-out visitor to `/login` (and back to where they were headed afterwards); `AdminRoute`
  sends a signed-in non-admin home. The server checks the role again on every admin endpoint, and the admin view shows a
  calm explanation instead of a broken page if it gets a 403 (a role withdrawn mid-session).
* A page can put something in the top bar's title slot with `TopBarTitle` (no page does today); otherwise
  `titleForPath` names the section.
* `ErrorBoundary` wraps the app, and each page group has a route error element, so an error inside a page keeps the shell on
  screen.

---

## 5. The design system

**Tokens.** `src/index.css` defines every colour as an `R G B` triplet in a CSS variable, one set per theme, chosen by
`data-theme` on `<html>`. `tailwind.config.js` exposes them as utilities (`bg-surface`, `text-fg-2`, `border-line/15`,
`bg-brand/20`), so alpha works. There are **no `dark:` variants**: the variables change instead.

| Token | Utilities | Role |
|---|---|---|
| `bg`, `surface`, `surface-2`, `surface-3` | `bg-bg`, `bg-surface`, ... | page, card, raised, pressed or inset |
| `line` | `border-line/15` | borders, always with alpha |
| `fg`, `fg-2`, `fg-3` | `text-fg`, ... | strong, body, muted |
| `brand`, `brand-2`, `brand-ink` | `bg-brand`, `text-brand-ink`, `bg-brand-gradient` | primary action, accents, text on brand |
| `teal`, `sky`, `violet` | `text-teal`, `bg-teal/15` | confirmed, information, a quiet accent |
| `success`, `warning`, `danger` | `text-danger`, ... | status |

Also: fonts `font-display` (Fraunces), `font-sans` (Inter), `font-mono` (JetBrains Mono); radii 8 to 32 px; shadows
`shadow-card`, `shadow-pop`, `shadow-glow` (the primary call to action only), `shadow-inset`; helpers `.tabular`
(aligned numerals), `.text-gradient`, `.glass` (navigation and overlays only), `.grain` (paper noise; the element must
be `relative`), `.perforation`, `.hairline`, `.font-display-soft`. Motion stays between 150 and 250 ms for state changes,
and every animation honours `prefers-reduced-motion` (use `useReducedMotion` from `motion/react`).

**Contrast.** Both themes were re-checked for WCAG AA (4.5:1 for text, 3:1 for large text and control boundaries). Form
controls use their own border strength, `--control-line` in `src/ui/ui.css`, about 70% of the line colour, so a field's
edge reaches 3:1. Do not lower token values without re-checking both themes.

**Theme.** `ui/brand/useTheme.ts` stores `system`, `dark` or `light` in `localStorage` under `trippilot-theme` (inside a
try/catch, because storage can be unavailable), and an inline script in `index.html` applies it before first paint. No
stored value means dark.

**The UI kit** (`src/ui`, always `import { Button } from '@/ui'`). Built on Radix primitives with
`class-variance-authority`; accessible by default (labels, focus-visible rings, keyboard), forwards `className` and `ref`.

| Group | Components |
|---|---|
| Surfaces | `Card` (+ `CardHeader`, `CardTitle`, `CardDescription`, `CardContent`, `CardFooter`), `Separator`, `Skeleton`, `Spinner`, `Kbd` |
| Actions | `Button` (variants `primary`, `secondary`, `outline`, `ghost`, `danger`, `link`; one `primary` per view), `Chip`, `SegmentedControl` |
| Forms | `Field`, `Input`, `Textarea`, `Select`, `Switch`, `Slider`, `NumberStepper`, `DateRangePicker` (ISO strings `YYYY-MM-DD`) |
| Overlays | `Dialog`, `Popover`, `Tooltip`, `DropdownMenu`, `Toaster` and `toast` |
| Display | `Tabs`, `Badge`, `Avatar`, `Progress`, `EmptyState`, `ErrorState` (friendly copy, never a raw stack) |
| Brand | `Logo`, `LogoMark`, `ThemeToggle`, `useTheme` |

**The signature components** (`src/ui/travel`): `Ticket` (a boarding-pass surface with side notches cut by a CSS mask, a
perforation, paper grain, an optional stamp and a stub), `Stamp` (the rotated "SANDBOX · TEST BOOKING" mark), `RouteLine`
(origin, dotted path with an animated plane, destination), `Barcode` (deterministic from a string), `DestinationArt`
(generative cover art for a city from gradients and a giant serif name; the mood follows the interests; no network
images), `BudgetRing` (a segmented donut with the remaining amount in the centre).

**The map** (`features/trip/results/sections/TripMap.tsx`, `tiles.ts`, `trip-map.css`) uses Leaflet with
**OpenStreetMap's standard tiles**, darkened in the dark theme with a CSS filter on the tile pane (never the pins), and
visible attribution. CARTO's basemaps were the brief's choice but now require an API key; set `VITE_MAP_TILES_DARK` and
`VITE_MAP_TILES_LIGHT` to keyed tile URL templates to use a different provider with no code change.

**Copy rule.** Nothing on screen speaks of AI, models, tokens or agents. Unit tests on the Plan, trip results, How it
works, Insights, Settings and Admin views fail if such words appear. Keep copy short, specific and honest, and state
"sandbox" plainly wherever a booking appears.

---

## 6. How to add a page

1. **Make the feature.** Create `src/features/<area>/` with a `<Area>View.tsx`, and next to it the data hook (a
   `<area>.ts` that imports `api` from `@/api/client`, with its own response type and a tolerant reader) and a pure model
   module for anything non-trivial. Build from the UI kit (`@/ui`) and the tokens; do not hard-code colours.
2. **Make the page.** Create `src/pages/<Area>Page.tsx`, a default export that wraps the view in `PageContainer` and
   `PageHeader` (`eyebrow`, `title`, `subtitle`, optional `actions`).
3. **Register the route.** In `src/app/router.tsx` add
   `const AreaPage = lazy(() => import('@/pages/AreaPage'));` and a child of the `AppShell` group,
   `{ path: 'area', element: page(<AreaPage />) }`. For an admin-only page wrap it in `AdminRoute` as `/admin` does.
4. **Add the navigation entry.** In `src/app/nav.ts` add an item (`to`, `label`, `short` for the phone tab bar, an icon from
   `lucide-react`, `adminOnly` if needed). The sidebar, the tab bar and the command palette pick it up.
5. **Handle every state.** Loading (a `Skeleton`), empty (`EmptyState` with an action), error (`ErrorState` with a retry)
   and any degraded case the backend can produce.
6. **Check it.** Both themes; widths 390, 768 and 1440 px with no horizontal scroll; touch targets of at least 44 px;
   keyboard use and visible focus; the copy rule; `npx tsc -b` clean.
7. **Test it** (next section): a component test with `renderApp`, MSW handlers for its endpoints, and pure-function tests
   for its model.

---

## 7. Tests

**Unit and component tests** run on Vitest with jsdom (`vite.config.ts`: `globals: true`, `css: false`, `e2e/` excluded).
`src/test/setup.ts` adds Testing Library's matchers and stubs the browser APIs jsdom lacks (`matchMedia`, object URLs,
`scrollIntoView`); `src/test/server.ts` starts **MSW**, which stands in for the backend; `src/test/utils.tsx` exports
`renderApp` (providers, router, a query client with retries off). Fixtures: `src/test/trip.ts` and
`src/test/fixtures/sample_itinerary.json` and `sample_booking.json`, copies of the backend's samples in
`tests/fixtures/travel/`. Tests sit next to the code as `*.test.ts(x)`. Run `npm test`, and `npx tsc -b` for types.

**End-to-end tests** run on Playwright (`npm run test:e2e`, from the `frontend` directory). `playwright.config.ts` starts
**six servers** (three backends, three Vite dev servers):

| Stack | Backend | UI | Purpose |
|---|---|---|---|
| main | `scripts.e2e_server` on 8001 | Vite on 5174 | everyday: a trip runs end to end in a fraction of a second |
| gated | `scripts.e2e_server` on 8002 with `AUTO_BOOK=false` | Vite on 5175 | booking waits for a person, so a run stays live until a test approves, denies or stops it |
| review | `scripts.e2e_server` on 8003 with `REVIEW_BEFORE_BOOKING=true` | Vite on 5176 | the product's default flow: the plan is shown first, and a test changes the flight or hotel, regenerates, or books |

`scripts/e2e_server.py` is the real application, orchestrator and MongoDB (the three databases `<prefix>_users`, `_travel` and
`_planner`, with a prefix that ends in `_e2e`, dropped and rebuilt on start; the gated stack uses `trippilot_gated_e2e` and the
review stack `trippilot_review_e2e`), with the language model and the travel providers faked and every
key overwritten. Specs live in `frontend/e2e/*.spec.ts`; `e2e/support/` has the API helpers (each test registers its own
account, so tests are independent), accessibility and layout checks, fixtures, and the stack ports. The suite blocks every
request that leaves the machine, so it works offline. The first run needs `npx playwright install chromium`. Run the
Vite and backend processes only through Playwright's config, or reuse servers you already started (`reuseExistingServer`
is on unless `CI` is set).

---

## 8. Dev-only routes

These exist only when `import.meta.env.DEV` is true, so they are absent from a production build. They are public (no
sign-in), outside the shell, but inside the providers and the theme.

| Route | What it is for |
|---|---|
| `/_design` | The UI kit's kitchen sink: every primitive and signature component in every variant. Open it in both themes for visual checks |
| `/_dev/results` | The finished-trip view over fixtures, with a switch between twelve scenarios (full success, over budget, hotel missing, flight missing, partial booking, booking failed, booking skipped, no booking, no rain chance, not booked yet, not booked and over budget, booking in progress), with no backend and no quota. `?scenario=over-budget` picks one directly |
| `/_dev/live` | A scripted live run you can play, or freeze on a state (running, retrying, waiting for approval, planned but not booked, failed, stopped, finished), with no backend and no quota |

The login screen also shows a "Use the demo account" button in development only.

---

## 9. Conventions

* **Imports** use the `@/` alias for `src/`. Barrel import the kit from `@/ui`.
* **Pages** are default exports and lazy; features export named components.
* **No tokens in storage.** The access token lives in memory only. `localStorage` holds only the theme, always inside a
  try/catch.
* **Money, dates and durations** go through `lib/format.ts` (`formatMoney`, `formatDate`, `formatDateRange`,
  `formatClock`, `formatDuration`, `formatRelative`, `pluralize`, ...), never ad hoc.
* **Strict TypeScript.** No `any` without a comment saying why.
* **Accessibility.** Semantic landmarks and one `h1` per page, labelled controls, visible focus, `aria-live` for progress,
  colour is never the only signal, reduced motion honoured.
* **Build size.** Everything `index.html` loads first is about 0.9 MB raw (286 KB gzipped): the app shell 203 KB, React 343 KB,
  data layer 97 KB, animation 166 KB, styles 92 KB. The heavier libraries load only where they are used: charts (408 KB raw,
  118 KB gzipped, the largest chunk) on Insights, the map (155 KB) and the markdown renderer (172 KB) on a trip.
