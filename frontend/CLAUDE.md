# CLAUDE.md for `frontend/`

Runway web app: Vite + React 19 + TypeScript + React Router + TanStack Query + Tailwind v4 + Radix primitives (unstyled). This file is enough to build a new screen correctly. The design system itself is in `../design/` (read `design/DESIGN.md` once per session; this file points to the parts you need). Rules marked **[enforced]** are checked by `npm test`, so CI fails if you break them.

## Commands (run in `frontend/`)

| Task | Command |
|---|---|
| Install | `npm install` (CI uses `npm ci`) |
| Dev server | `npm run dev` (http://localhost:5173): every screen talks to the real API through the `/api` proxy (API on :8000, or set `VITE_API_TARGET`). `npm run dev:demo` (`VITE_DEMO=1`): everything on the in-memory demo, signed in as Maya. |
| Typecheck | `npx tsc --noEmit -p tsconfig.app.json` |
| Build | `npm run build` (runs `tsc -b`, then `vite build`) |
| Lint | `npx oxlint` (the two fast-refresh warnings in `Badge.tsx` and `AppState.tsx` are known and harmless; errors are not) |
| Unit tests + design guard | `npm test` (= `vitest run`; picks up `tests/unit/**/*.test.ts` and `src/**/*.test.ts`; a test that imports from `src/` lives in `src/`, e.g. `src/data/realApi.test.ts`) |
| Playwright (screenshots + interactions) | `npx playwright test` (starts two dev servers itself; picks up only `tests/*.spec.ts`). Project `demo` (port 5173, `VITE_DEMO=1`) runs every spec except `real-api.spec.ts`; project `real-api` (port 5176, real data layer) runs `tests/real-api.spec.ts`, which answers every `/api` call with `page.route` |

Before you say a change is done: typecheck, build, `npm test`, `npx oxlint`, `npx playwright test` all pass.

## Directory map

```
frontend/
  index.html                 Vite entry. No fonts, no external links. [scanned]
  vitest.config.ts           Vitest: only tests/unit/**/*.test.ts
  playwright.config.ts       1440x900 viewport, deviceScaleFactor 2, testDir ./tests (*.spec.ts only)
  src/
    main.tsx                 QueryClientProvider + <App/>
    App.tsx                  (demo only: waits for useRunway()) -> <AppStateProvider> -> <BrowserRouter> -> <Routes>. Screens take no props. Signed-in screens go inside the <RequireAuth/> route, BEFORE the "*" fallback (which renders `NotFound`); /login and /register sit under <PublicOnly/>
    index.css                @import tailwindcss, design/tokens/tailwind-theme.css, styles/base.css (via @design alias)
    styles/base.css          Token variables (:root) + component classes from DESIGN.md section 11. Edit only to match DESIGN.md
    screens/                 One file per screen (Home.tsx). Screen = function Screen(), data from hooks in src/data/
    components/              Shared composites: NavCapsule, PageShell, ClassCard, ComingUpRow (+DateTile), GradeBar, WeekBars, ChangeCard (+SourceDrawer), UpdatesList, WeekGrid, BusynessChart, PlanHistory, BlockDrawer, WhyList, SourceDocDrawer, ConfidenceCard, GoalCard, RevisionCard, AuthCard, AuthGate (RequireAuth, PublicOnly), AccountCard; settings/ (InviteCard, SupportersCard, StoredDataCard, AutonomyCard, ConnectionsCard, CanvasFilesCard); supporter/ (SupporterShell, StudentCard, BusyStrip, HelpCard, NoteForm, shares.ts); admin/ (AdminShell, StatCard, RunsTable, HeldList, EvalCard, UsageCard, pct.ts)
    components/ui/           Primitives: Button (+LinkButton), Badge (+StatusBadge), Modal, QuoteBlock, Drawer, Tabs (TabsRoot, SegmentedList, TabPanel, TabCount, SegmentedToggle), TextField, Toast, Switch, RadioPills
    components/icons/        Icon.tsx: <Icon name/> and <Logo/>; the only icons allowed
    data/                    demo.ts (types, CLASS_COLOR, fetchRunway), useRunway.ts (the hook), contract.ts (API types), notifications.ts (demo stand-in for contract 3.5), useNotifications.ts (useNotifications, useCard, useDecisions), plan.ts (demo stand-in for contract 3.4), usePlan.ts (usePlanWeek, usePlanTerm, usePlanVersions, useFreeSlots, usePlanActions), connect.ts (demo stand-in for contract 3.2: pair code, devices, first-sync progress), useConnect.ts (useConnectStatus, useSyncProgress, usePairCode), demoFlags.ts (test-only demo switches), mode.ts (DEMO; LOCAL_ONLY = DEMO since S5, + DEMO_TAIL: result copy says what the demo really did, DESIGN §3.54), useSession.ts (useSession, syncLabel), home.ts + useHome.ts (Home and class list: real `/api/home`, `/api/classes`, or demo adapters), queryClient.ts (the QueryClient: no retry on 4xx, a 401 signs out locally), api.ts (fetch client: cookie, CSRF header, ApiFailure), auth.ts (fetchMe, login, register, logout, acceptInvite), useAuth.ts (useMe, useAuthActions incl. joinWithCode, useAuthNote), settings.ts (demo stand-in for contract 3.7: settings, devices, sharing, invites, revoke, export, delete), useSettings.ts (useSettings, useDevices, useSharing, useSettingsActions), supporter.ts (demo stand-in for contract 3.8: roster, summary, notes), useSupporter.ts (useRoster, useSummary, useSendNote), admin.ts (demo stand-in for contract 3.9; evals copied from the real eval run), useAdmin.ts (useAdminStats, useRuns, useTrace, useHeld, useUsage, useEvals, useDecideHeld), classes.ts (demo stand-in for contract 3.3: fetchClass, putConfidence, putGoal, fetchSource), useClass.ts (useClass, useSource, useSetConfidence, useSetGoal)
    lib/format.ts            Date, time, hour and grade helpers that follow the DESIGN.md copy rules
    lib/ago.ts               agoLabel(iso, now) ("12 min ago"), todayIn(timezone) (ISO date in the student's zone)
    lib/useAction.ts         Lock-and-relabel behaviour for buttons that do work
    state/AppState.tsx       Cross-screen client state (bell count, derived from the notifications query)
    lib/cards.ts             Decision-card copy helpers: whenLabel, dateWords, itemShort, answerLine, revertedLine, BASIC_LINE
    lib/authErrors.ts        authErrorLine(error, action), EMAIL_SHAPE
    lib/syncLog.ts           First-sync log helpers: splitLine ("label · count"), currentLine, canvasHost, percent
    lib/plan.ts              Week-grid geometry (HOUR_PX, FIRST_HOUR, LAST_HOUR, blockTop, blockHeight) and defaultWeek(term)
  tests/
    home.spec.ts             Playwright interaction tests (pattern to copy); notifications.spec.ts, plan.spec.ts, auth.spec.ts, class.spec.ts, settings.spec.ts, supporter.spec.ts, admin.spec.ts, routes.spec.ts, layout.spec.ts, state-copy.spec.ts (QA1 guards and demo copy), revision.spec.ts (class page revision set); a11y.spec.ts + a11y-audit.ts (every screen and state: axe-core with no violations, plus names, labels, headings, contrast, target size, titles, focus rings)
    screens.spec.ts          Playwright screenshots: SCREENS map of route -> mock-up name, saved to tests/shots/ (git-ignored)
    unit/checker.ts          The design-rules checker (pure functions)
    unit/design-rules.test.ts  Scans src/ + index.html + package.json, plus tests of the checker itself
```

Path aliases: `@/` = `src/`, `@design/` = `../design/` (works in Vite and `tsconfig.app.json`).

## Data rule

- Screens read data **only through hooks in `src/data/`** (`useHome`, `useClasses`, `usePlanWeek`, `useNotifications`, `useSession`, ...), typed with `src/data/contract.ts`. Every data module has two branches: the real API through `api()` (default), or the in-memory demo built from `design/data/demo-data.json` when `VITE_DEMO=1`. Never `import ... from '@design/data/demo-data.json'` (or any JSON/`fetch`) in a screen or component; only `src/data/demo.ts` loads the JSON, behind a build-time `VITE_DEMO` check, so a real build does not ship it (`grep -r "Maya Okafor" dist` finds nothing).
- The signed-in person, today's date (in their time zone) and the sync line come from `useSession()`. A 401 from any signed-in call clears the cache and signs out locally (`data/queryClient.ts`), so the guard sends the visitor to `/login`.
- API response shapes live in `src/data/contract.ts` and are specified in `docs/api-contract.md`; change both together. The `Runway` type in `@/data/demo` is for the demo adapters only.
- Numbers on screen must match `design/data/demo-data.json` and be consistent across screens. Do not hardcode a number that exists in the data; compute or read it.
- Decision-card actions (answer, undo, redo, revert date) go through `useDecisions()` in `src/data/useNotifications.ts` (`POST /api/decisions/{id}/…`; demo: in memory). In real mode they also refresh the plan, Home and `me`.

## Shared components and utilities (reuse before you write)

Props below are exact. Import with the `@/` alias.

### UI primitives (`components/ui/`)

| Component | File | Props | Use when | Example |
|---|---|---|---|---|
| `Button` | `ui/Button.tsx` | `variant?: 'ink' \| 'ghost' \| 'link'` (default `ghost`), `sm?`, `destructive?`, `busy?`, `busyLabel?`, plus all `<button>` props, `children` | Any action. Pill by construction. `ink` = the one primary per card. `destructive` = red ghost ("Delete everything…"). `busy` disables it and shows `busyLabel`. | `<Button variant="ink" busy={a.busy} busyLabel="Applying…" onClick={a.fire}>Apply</Button>` |
| `LinkButton` | `ui/Button.tsx` | React Router `LinkProps` + `variant?`, `sm?` | A route link that looks like a pill | `<LinkButton to="/plan" variant="ghost">Open plan</LinkButton>` |
| `Badge` | `ui/Badge.tsx` | `tone: 'info' \| 'neutral' \| 'attention' \| 'warn' \| 'success'`, `dot?: string` (CSS colour), `className?`, `children` | A status pill whose words are not in the status map | `<Badge tone="success">Plan updated</Badge>` |
| `StatusBadge` | `ui/Badge.tsx` | `status: string` | Any status word from DESIGN.md section 8. Maps to a tone (`STATUS_TONE`) and adds the amber dot for "Date changed" / "Needs your answer". Unknown words fall back to neutral. | `<StatusBadge status="On track" />` |
| `Modal` | `ui/Modal.tsx` | `open`, `onOpenChange(open)`, `title`, `description?`, `children` | Confirm dialogs (Radix Dialog: focus trap, Esc, aria, focus returns to the opener). 480px glass over `rgba(10,19,23,0.25)`. Put `p-ink` + `p-ghost` buttons in `children`. | `<Modal open={o} onOpenChange={setO} title="Keep the old date?">…</Modal>` |
| `Drawer` | `ui/Drawer.tsx` | `open`, `onOpenChange(open)`, `title`, `children` | Side panel for sources (DESIGN §3.22). Same behaviour as Modal. | `<Drawer open={o} onOpenChange={setO} title={card.title}>…</Drawer>` |
| `TabsRoot`, `SegmentedList`, `TabPanel`, `TabCount` | `ui/Tabs.tsx` | `TabsRoot { value, onValueChange }`; `SegmentedList { label, items: { value, label, badge? }[] }`; `TabPanel { value }`; `TabCount { n, warn? }` | Segmented control (DESIGN §3.3) on Radix Tabs: arrow keys, `aria-selected`. | see `screens/Notifications.tsx` |
| `SegmentedToggle` | `ui/Tabs.tsx` | `label`, `value`, `onChange(v)`, `items: { value, label }[]` | Same capsule as a `role="group"` of `aria-pressed` buttons, when the choice swaps one region instead of tab panels (Plan Week/Term, DESIGN §3.25) | `<SegmentedToggle label="Plan view" value={v} onChange={setV} items={[...]} />` |
| `Toast` | `ui/Toast.tsx` | `message: string \| null`, `onDone()`, `align?: 'center' \| 'start'` (start = bottom-left, Settings) | Confirm a thing the student just did (DESIGN §3.40): fixed bottom-centre `role="status"`, `.tooltip` style, 4 s. Keep one per screen. | `<Toast message={toast} onDone={() => setToast(null)} />` |
| `Switch` | `ui/Switch.tsx` | `checked`, `onCheckedChange`, `label`, `describedBy?` | On/off settings (DESIGN §3.42): Radix Switch with `.tog`/`.knob`, 44px target | `<Switch label="Grades" checked={g} onCheckedChange={setG} />` |
| `RadioPills` | `ui/RadioPills.tsx` | `label`, `value`, `onChange(v)`, `options: {value,label}[]` | Pick one of a few (DESIGN §3.41): Radix RadioGroup of `.pill.sm`, chosen = `p-ink`, arrows move | `<RadioPills label="Relationship" value={r} onChange={setR} options={…} />` |
| `TextField` | `ui/TextField.tsx` | `label`, `error?`, `hint?`, plus all `<input>` props (forwards `ref`) | Any text input (DESIGN §3.16): visible label, 44px `.input`, error/hint linked by `aria-describedby`, `aria-invalid` | `<TextField label="Email" type="email" error={err} value={v} onChange={...} />` |
| `QuoteBlock` | `ui/QuoteBlock.tsx` | `source: string`, `children` | Evidence quote with source line. It adds the curly quotes; do not add your own. | `<QuoteBlock source="Canvas announcement · Prof. Dana Lee">{text}</QuoteBlock>` |

### Icons (`components/icons/Icon.tsx`)

| Component | Props | Use when | Example |
|---|---|---|---|
| `Icon` | `name: IconName`, `size?`, `label?` | Any icon. Names: `bell settings sync check close send arrow-up arrow-down arrow-flat arrow-right chevron-right document`. Decorative (`aria-hidden`) unless `label` is set. | `<Icon name="send" />` inside a `<button className="iconbtn" aria-label="Send">` |
| `Logo` | `size?` (26) | Nav wordmark mark only | `<Logo />` |

To add an icon: it must exist in `design/icons/`. Copy its path data and size/stroke from `design/icons/README.md` into the `ICONS` table; keep `currentColor`.

### Composites (`components/`)

| Component | File | Props | Use when | Example |
|---|---|---|---|---|
| `PageShell` | `PageShell.tsx` | `children`, `maxWidth = 1280`, `gap = 28`, `nav: 'main' \| 'setup' = 'main'` | Wrap every screen: backdrop (`.app`), content column, `NavCapsule`, `<main>`. Narrow pages: Connect/Supporter summary 1120, Notifications 1040. Home uses `gap={32}`. | `<PageShell maxWidth={1040}>…</PageShell>` |
| `NavCapsule` | `NavCapsule.tsx` | `variant: 'main' \| 'setup' = 'main'` (name, initials and sync line from `useSession()`) (setup = wordmark + "Setting up for …", Connect only) | Rendered by `PageShell`; do not render it yourself. Student tabs, sync label, bell with Needs-you count (from `useAppState`), avatar to `/settings`. Active tab is by path prefix. Supporter pages use `supporter/SupporterShell` instead (exports `Wordmark` for it); admin pages use `admin/AdminShell`. | (via PageShell) |
| `ClassCard` | `ClassCard.tsx` | `c: ClassSummary` (contract; `color` is a token name like `class-stat`; grade, goal, label, next may be null, DESIGN §3.56) | Home class grid. Whole card links to `/classes/{key}`. | `{home.classes.map((c) => <ClassCard key={c.key} c={c} />)}` |
| `ComingUpRow` | `ComingUpRow.tsx` | `a: ComingUpItem`, `code` (class code, dropped from the title), `thisWeek(d: Date) => boolean` | A due-date row (date tile, title, meta, status badge, "was Wed Dec 9" for moved items). | `<ComingUpRow a={a} code="ECON 101" thisWeek={inWeek} />` |
| `DateTile` | `ComingUpRow.tsx` | `date: Date`, `warn?` | The 52px date tile; `warn` = due this week (red weekday). | `<DateTile date={due} warn />` |
| `GradeBar` | `GradeBar.tsx` | `grade`, `goal`, `needsAttention?`, `thick?` | Grade progress bar on the 70-100% scale with goal tick. `thick` = 8px (class page). Has an `aria-label`. | `<GradeBar grade={84.6} goal={88} />` |
| `WeekBars` | `WeekBars.tsx` | `days: Home['hoursByDay']` (seven `{date, hours, isToday}`), `blocks: PlanBlock[]` (contract, for tooltips) | Home "This week" bars with day tooltips; a bar opens `/plan?day=Mon`. Keyboard: tooltip shows on focus. | `<WeekBars days={home.hoursByDay} blocks={week.blocks} />` |
| `WeekGrid` | `WeekGrid.tsx` | `week: PlanWeek`, `today: string` (ISO), `onOpenBlock(b)`, `focusItem?: string` | Plan week grid (DESIGN §4.3): blocks with Why tooltip, events, deadline chips, done state. Day headers have `id="day-Mon"`. `focusItem` (an assessment name from `?item=`) fades blocks for anything else. | see `screens/Plan.tsx` |
| `PlanViewSwitch` | `PlanViewSwitch.tsx` | `current: 'day' \| 'glance'` | Day by day / At a glance links (DESIGN §3.36) in the Plan and Glance headers; they keep `?week=`. | `<PlanViewSwitch current="day" />` |
| `WeekStepper` | `WeekStepper.tsx` | `weekStart`, `today` (ISO), `onChange(week)` | Previous / next week arrows and "This week" (DESIGN §3.59), on Plan and Glance. | `<WeekStepper weekStart={w.weekStart} today={today} onChange={(w) => setParams({ week: w })} />` |
| `GlanceGrid` | `GlanceGrid.tsx` | `glance: Glance` | Week at a glance grid (DESIGN §4.4): lanes, prep bars (links), due tiles, calendar lane, overlap row. | see `screens/Glance.tsx` |
| `ConfidenceChips` | `ConfidenceChips.tsx` | `chips`, `real`, `onChange(key, label)`, `onReset`, `failed` | What-if chips above the glance grid: cycle levels, ink border when changed, Reset, preview status line. | see `screens/Glance.tsx` |
| `BusynessChart` | `BusynessChart.tsx` | `term: PlanTerm` | Term busyness bars + breakdown (DESIGN §4.1) | `<BusynessChart term={t} />` |
| `PlanHistory` | `PlanHistory.tsx` | `versions: PlanVersion[]`, `today`, `onClose` | "Past changes" aside (plan history, closed by default) with restore confirm (DESIGN §3.27) | see `screens/Plan.tsx` |
| `WhyList` | `WhyList.tsx` | `label`, `rows: WhyRow[]`, `note?`, `onSource(id)` | "Why Runway says …" rows with arrow chips and source links (DESIGN 03, §3.34) | see `screens/ClassPage.tsx` |
| `SourceDocDrawer` | `SourceDocDrawer.tsx` | `id: string \| null`, `onClose` | The source behind a derived number, highlighted part in `<mark>` (§3.34) | `<SourceDocDrawer id={src} onClose={() => setSrc(null)} />` |
| `GoalCard` | `GoalCard.tsx` | `detail: ClassDetail` | "Set your goal" letters (A, AB, B, BC, C) and one primary "Save goal" (`PUT /api/classes/{key}/goal`, DESIGN §3.58) | `<GoalCard detail={d} />` |
| `ConfidenceCard` | `ConfidenceCard.tsx` | `detail: ClassDetail` | Confidence slider, blend sentence, confirm above +0.10 (§3.35) | `<ConfidenceCard detail={d} />` |
| `RevisionCard` | `RevisionCard.tsx` | `classKey`, `code` | Practice questions for the next exam or quiz from the class's files, each with its excerpt and file (§3.60); `src/data/revision.ts` | `<RevisionCard classKey={d.class.key} code={d.class.code} />` |
| `AuthCard` | `AuthCard.tsx` | `title`, `subtitle`, `children`, `footer` | Signed-out pages: wordmark + centred 440px glass card, no nav (DESIGN §3.31) | see `screens/Login.tsx` |
| `RequireAuth`, `PublicOnly` | `AuthGate.tsx` | none (route elements with `<Outlet/>`) | Wrap signed-in routes / sign-in routes in `App.tsx` | `<Route element={<RequireAuth />}>…</Route>` |
| `AccountCard` | `AccountCard.tsx` | none | Who is signed in + "Sign out" (DESIGN §3.32) | Settings → Connections |
| `InviteCard`, `SupportersCard`, `StoredDataCard`, `AutonomyCard`, `ConnectionsCard` | `settings/*.tsx` | data from `useSettings`/`useSharing`/`useDevices`; Invite takes `onToast(msg)` | The 07 Settings cards (DESIGN §6 07, §3.39–3.45). StoredDataCard holds the typed DELETE modal. | see `screens/Settings.tsx` |
| `CanvasFilesCard`, `CanvasFilesSetup` | `settings/CanvasFilesCard.tsx` | `settings: Settings`, `setup?`; `CanvasFilesSetup` takes none and loads settings itself | Which Canvas files Runway may read, and the size limit (DESIGN §3.62); Settings → Connections and the Connect page | `<CanvasFilesCard settings={s} />` |
| `BlockDrawer` | `BlockDrawer.tsx` | `block: PlanBlock \| null`, `today: string` (ISO, for the later-day guard), `onClose` | Study block drawer: what to study, Mark done, Skip and re-plan, Pick a time (DESIGN §3.26, §3.61) | `<BlockDrawer block={b} today={data.today} onClose={...} />` |

Components that live inside `screens/Home.tsx` (`NeedsYouQuestion`, `WhatRunwayChanged`, `AlsoToday`, `Figure`, `KV`) are local. If a second screen needs one, move it to `components/` first, then import it in both places. Home's question and change cards use their own layout from the 02 mock-up (different labels: "Undo plan, keep new date", "Revert the date too…") but read and change the same card state as `ChangeCard` through `useDecisions()`.

### Hooks, state, data (`lib/`, `state/`, `data/`)

| Item | File | Signature | Use when |
|---|---|---|---|
| `useRunway()` | `data/useRunway.ts` | `() => { data: Runway \| undefined; isLoading: boolean }` | Demo mode only, inside `src/data/` and `App.tsx`. Screens never call it. |
| `useSession()` | `data/useSession.ts` | `() => { name, initials, today (ISO date), sync: { state, label }, needsYouCount }` | Who is signed in, today's date in their zone, the nav's sync line ("Synced 12 min ago", "Syncing…", "Log into Canvas", "Install the extension"). |
| `useHome()`, `useClasses()` | `data/useHome.ts` | queries `['home']` (contract `Home`), `['classes']` (`ClassesResponse`) | Home and `/classes`. Card state still comes from `useNotifications`. |
| `Runway`, `ClassData`, `Assessment`, `PlanBlock` | `data/demo.ts` | types | Demo adapters in `src/data/` only; components use `contract.ts` types. |
| `CLASS_COLOR` | `data/demo.ts` | `Record<classKey, 'var(--class-…)'>` | Fallback for the five demo keys only; components use `useClassColor()`. |
| `useClassColor()` | `data/useClassColor.ts` | `() => (key) => 'var(--class-…)'` | The colour of a class dot, bar edge or tile: the course's stored `color` token from `/api/classes`, so a real key like `CS540` is not grey. Never write a class hex. |
| `useAction(run, delayMs = 350)` | `lib/useAction.ts` | returns `{ busy, error, fire }` | Every button that does work (INTERACTIONS "Global"): lock, relabel, ignore second press, set `error` if `run` throws. `const undo = useAction(() => setChange('undone'))`, then `<Button busy={undo.busy} busyLabel="Undoing…" onClick={undo.fire}>`. If `error`, show the inline "Couldn't …. Your plan didn't change. Try again." line in `warn-text` 14px. |
| `useAppState()` / `AppStateProvider` | `state/AppState.tsx` | `{ needsYouCount }` | Bell count. Throws outside the provider. |
| `useNotifications()`, `useCard(id)`, `useDecisions()` | `data/useNotifications.ts` | query `{ data: { needsYou, updates, unresolvedIds }, isLoading, isError, refetch }`; `{ decide(id, 'undo' \| 'redo' \| 'revert-date' \| 'answer-yes' \| 'answer-no'), reopen(id), read(ids) }` | Decision cards (contract `DecisionCard`). Home, Notifications and the bell share this state. Wrap calls in `useAction`. Demo switches for tests: `sessionStorage['runway.demo'] = '{"fail":"undo"}'` (also `empty`, `delayMs`, `basic`). |
| `useMe()`, `useAuthActions()` | `data/useAuth.ts` | query `['me']`: `Me` \| `null` (signed out); `{ signIn(email, pw), signUp(name, email, pw), signOut(note = 'signedOut' \| 'deleted') }`; `useAuthNote()` reads the note Login shows | Sign-in state and actions. Throws `ApiFailure` (`code`: `invalid_credentials`, `rate_limited`, `validation_failed` + `fields`, `csrf_failed`, `network`). Demo switches: `signedOut`, `fail: 'login' \| 'login-limit' \| 'login-network' \| 'register' \| 'register-taken' \| 'logout' \| 'me'`. |
| `api<T>(path, { method, body })`, `seg(id)`, `isNotFound(e)` | `data/api.ts` | same-origin `/api` fetch with the session cookie and `X-CSRF-Token` on unsafe methods; `seg` checks an id before it goes into a path | Every real endpoint goes through it (only `src/data/` calls it). |
| `useSettings()`, `useDevices()`, `useSharing()`, `useSettingsActions()` | `data/useSettings.ts` | queries `['settings']`, `['settings','devices']`, `['sharing']`; `{ setAutonomy, saveSettings, forgetDevice, invite, revoke, download, deleteAll }` | Settings screen. Sent invites come back as `sharing.pendingInvites` (`PendingInvite`). Demo failures: `fail: 'settings' \| 'sharing' \| 'autonomy' \| 'files' \| 'device' \| 'invite' \| 'revoke' \| 'export' \| 'delete'`, `noSupporters`. |
| `useRoster()`, `useSummary(id)`, `useSendNote(id)` | `data/useSupporter.ts` | queries `['supporter', …]`; mutation `(text) => void` | Supporter pages. Demo: `role: 'supporter'` (or sign in as `advisor@example.com`), `fail: 'roster' \| 'summary' \| 'note'`, `noStudents`, `supporterGrades`. |
| `useAdminStats()`, `useRuns()`, `useTrace(id, on)`, `useHeld()`, `useUsage()`, `useEvals()`, `useDecideHeld()` | `data/useAdmin.ts` | queries `['admin', …]`; mutation `{ id, action: 'release' \| 'discard' }` refreshes held + stats | Admin pages. Demo: `role: 'admin'` (or sign in as `admin@example.com`), `fail: 'stats' \| 'runs' \| 'trace' \| 'held' \| 'release' \| 'discard' \| 'usage' \| 'evals'`, `noHeld`. |
| `RequireAuth({ roles })` | `components/AuthGate.tsx` | route element | Role gate: anyone else goes to their own start page (student `/`, supporter `/supporter`, admin `/admin`). |
| `updatedLabel(iso, today)`, `weekName(start, today)` | `lib/format.ts` | `-> "today 9:12 am"`, `"yesterday"`; `-> "This week"`, `"Dec 7"` | Supporter "Updated …" lines and busy-strip labels. |
| `usePageTitle(title)` | `lib/usePageTitle.ts` | `(string \| null) => void` | Every screen: sets "{title} · Runway". `components/RouteAnnouncer.tsx` (in `App.tsx`) reads it aloud after navigation. |
| `recentLabel(iso, today)` | `lib/format.ts` | `-> "Today 9:24 am"`, `"Tue 8:14 pm"` (last 7 days), `"Fri Nov 20"` | "Last viewed", "Last sync", view-log times. |
| `parseLocal(s)` | `lib/format.ts` | `"2026-12-11[T11:00]" -> Date` (local, no timezone shift) | Parse every date string from the data. |
| `dayShort`, `monthDay`, `weekdayMonthDay`, `longDate` | `lib/format.ts` | `Date -> "Fri"`, `"Dec 11"`, `"Fri Dec 11"`, `"Monday, November 30"` | Date labels. |
| `clock(d)`, `hourLabel(h)` | `lib/format.ts` | `Date -> "11:59 pm"`; `14.5 -> "14:30"` | Times in the DESIGN.md format. |
| `addDays`, `startOfDay` | `lib/format.ts` | `(Date, n) -> Date`; `Date -> Date` | Date maths. |
| `numberWord(n)` | `lib/format.ts` | `2 -> "Two"` | Words before numbers in sentences. |
| `gradePos(pct)` | `lib/format.ts` | `pct -> 0..100` | Position on the 70-100% grade scale. |
| `hours(h)` | `lib/format.ts` | `31.5 -> "31.5 h"` | Hours. |
| `clockShort(d)`, `dueLabel(iso)` | `lib/format.ts` | `Date -> "11 am"`; `"2026-12-11T11:00" -> "Fri Dec 11, 11 am"`, `"2026-12-16" -> "Wed Dec 16"` | Due dates in sentences and rows. |
| `useClass(key)`, `useSource(id)`, `useSetConfidence(key)` | `data/useClass.ts` | query `['class', KEY]` (`ClassDetail` or null for an unknown class); `(value, runway) => Promise<ConfidenceResult>` | Class page. Demo switches: `fail: 'class' \| 'confidence' \| 'source'`, `delayMs`. |
| `rangeLabel`, `shortHour`, `hourOf`, `gutterLabel` | `lib/format.ts` | `(10, 12) -> "10–12"`, `(14, 15.5) -> "2–3:30"`; ISO -> 10.5; `14 -> "2 pm"` | Week-grid times. |
| `useGlance(week, overrides)` | `data/useGlance.ts` | `{ data, real, isLoading, isError, previewFailed, refetch }` | Week at a glance (contract `Glance`). `overrides` non-empty = the what-if preview; `real` is the view without overrides. Demo switches: `fail: 'glance' \| 'preview'`, `emptyGlance`, `delayMs`. |
| `useConnectStatus()`, `useSyncProgress(syncId)`, `usePairCode()` | `data/useConnect.ts` | status query (polls every 2 s until a device is paired); progress query (polls every 1 s until `done`); `() => Promise<PairCodeResponse>` | Connect screen. Demo switches: `connect: 'new' \| 'syncing' \| 'done' \| 'failed'`, `syncFrozen`, `fail: 'pair-code' \| 'progress'`, `delayMs`. |
| `usePlanWeek(week?)`, `usePlanTerm(on)`, `usePlanVersions()`, `useFreeSlots(on, week?)`, `usePlanActions()` | `data/usePlan.ts` | queries under `['plan', …]`; `{ done(id, done), skip(id), move(id, startsAt), restore(v, basedOn) }` | Plan screen data and actions. Demo switches: `fail: 'done' \| 'skip' \| 'move' \| 'restore'`, `emptyPlan`, `allFits`, `quietNote`, `basicWhy`, `delayMs`. |

### CSS classes already in `styles/base.css` (use these, do not re-style)

`glass` (Tailwind utility from the kit: cards, nav, segmented controls), `well`, `quote`, `pill` + `p-ink` / `p-ghost` / `p-link` / `p-dis` / `sm` / `destructive`, `tab` (active via `aria-current="page"`, `aria-selected="true"` or `data-state="active"`), `iconbtn`, `badge badge--{info,neutral,attention,warn,success}`, `row` (hover tint), `chk` (checkbox, `aria-pressed`), `tog` + `.knob` (switch, `aria-checked` or `data-state="checked"`), `dot`, `cap` (12px caption), `h1-display`, `h1`, `h2`, `meta`, `num` (tabular numbers), `page`, `nav-capsule`, `tooltip` (Radix tooltip content), `event` (calendar event hatch), `skeleton` (loading bar), `app` (backdrop). Tailwind's `sr-only` is used for screen-reader-only text. Tailwind utilities from `design/tokens/tailwind-theme.css` (`bg-ink-deep`, `text-steel`, `rounded-card`, `text-page-title`, ...) are fine too. Existing code mostly uses inline `style` with CSS variables (`var(--steel)`); both are accepted as long as only tokens are used. `textlink` (a link outside a sentence: 44px target, DESIGN §3.51). Mobile (under 768px, DESIGN §12): `nav-main` (bottom tab bar), `stack-sm` (a two-column grid that becomes one column), `plan-body`, `toast-host`.

### Not built yet (build them when a screen needs them, as `components/ui/*`, following DESIGN.md section 3 and the matching mock-up)

Checkbox (`.chk`), Textarea (section 3.16), SourceChip (3.18), Tooltip wrapper (Radix + `.tooltip`; see `WeekBars`), Skeleton, Dot, Well, NeedsYouItem. Reuse the existing class (`.chk`, `.tog`, `.skeleton`, ...) instead of writing new CSS.

## Screens (DESIGN.md section 6, INTERACTIONS.md)

PNG = pixel reference (`design/mockups/png/...`, 2880 px wide). HTML = exact markup/CSS (`design/mockups/html/...`, same names with `.html`). Build order is DESIGN.md section 13 step 4. Routes with a link already in the code are marked; other routes are suggestions. Anything unmatched renders `screens/NotFound.tsx` (DESIGN §3.53).

| Order | Screen | Status | Route | Mock-up PNG | INTERACTIONS section |
|---|---|---|---|---|---|
| 1 | 02 Home | Built (`screens/Home.tsx`), real data since S5 with loading, error and no-classes states (DESIGN §3.56). Missing: the Canvas-expired Needs-you row | `/` | `design/mockups/png/student/02-home.png` | 02 Home |
| 2 | 04 Plan, day by day | Built (`screens/Plan.tsx`): week grid, Why tooltips, block drawer, fit banner + free time list, Week/Term, plan history with restore, quiet note, loading/empty/error states | `/plan` (linked: `/plan?day=Mon`, `/plan?block={id}` opens that block) | `design/mockups/png/student/04-plan.png` | 04 Plan |
| 3 | 04b Week at a glance | Built (`screens/Glance.tsx`): week picker (`?week=`), confidence chips with what-if preview and Reset, prep lanes, due tiles, calendar lane, overlap row, prep bar → `/plan?item=`, loading/empty/error states | `/plan/glance` (keeps "Plan" tab active) | `design/mockups/png/student/04b-week-at-a-glance.png` | 04b |
| 4 | 05 Notifications | Built (`screens/Notifications.tsx`): tabs, change/question cards in every state, updates rows, source drawer, loading/empty/error/Basic update states | `/notifications` (linked from bell) | `design/mockups/png/student/05-notifications.png` | 05 |
| 5 | 03 Class page (STAT 301) | Built (`screens/ClassPage.tsx`): hero, Why panel with source drawer, What to study, Coming up, confidence slider with confirm; basic page for classes without an AI write-up; loading/not-found/error states. `/classes` list built (`screens/Classes.tsx`) | `/classes/:key` (linked from `ClassCard`) | `design/mockups/png/student/03-class-stat301.png` | 03 |
| 6 | 06 Study Buddy | Built narrow (Dec 9), then widened (Dec 10): cancelled, placeholder, moved, done, add or remove study blocks; `screens/StudyBuddy.tsx`, `data/buddy.ts` | `/study-buddy` | `design/mockups/png/student/06-study-buddy.png` | 06 |
| 7 | 01 Connect | Built (`screens/Connect.tsx`): setup nav, step cards, pairing card with code and expiry, live first-sync log, trust box; loading, error, failed-sync and expired-code states | `/connect` | `design/mockups/png/student/01-connect.png` | 01 |
| 8 | 07 Settings, Sharing | Built (`screens/Settings.tsx`, F7): sub-nav with Connections, Autonomy, Sharing, Privacy and data | `/settings` (= Sharing), `/settings/{connections,autonomy,sharing,privacy}` | `design/mockups/png/student/07-settings-sharing.png` | 07 |
| 9 | 08a Supporter roster | Built (`screens/Supporter.tsx`, F8); supporter role only | `/supporter` | `design/mockups/png/supporter/08a-supporter-roster.png` | 08 |
| 10 | 08b Supporter summary | Built (`screens/SupporterSummary.tsx`, F8) | `/supporter/students/:id` | `design/mockups/png/supporter/08b-supporter-summary.png` | 08 |
| 11 | 09 Admin | Built (`screens/Admin.tsx`, F9); admin role only | `/admin`, `/admin/{held,usage,evals}` | `design/mockups/png/admin/09-admin.png` | 09 |
| - | Sign in, Create account | Built (`screens/Login.tsx`, `screens/Register.tsx`, `components/AuthGate.tsx`): redirect when signed out, field and server errors, sign out | `/login`, `/register` | none (DESIGN §3.29) | Sign in and create account |
| - | Enter a code (supporters) | Built Dec 10 (`screens/Join.tsx`): a student's invite code, with a new supporter account or the signed-in one | `/join`, `/join/:code` | none (sign-in card) | 08c |

"Classes" list (`/classes`, linked from the nav and "See all") has no mock-up; built from `ClassCard` in a grid (DESIGN §3.33).

## How to build a screen (checklist)

1. **Read the design first.** Open the mock-up PNG (Read tool) and the HTML file of the same name. Read that screen's section in `design/DESIGN.md` section 6 and in `design/INTERACTIONS.md`. When DESIGN.md and a mock-up disagree, DESIGN.md wins.
2. **Plan the pieces.** List every block on the mock-up and match it to a component from the catalog above. Write down what is missing. Build missing parts as shared components in `components/` or `components/ui/` (not inside the screen file) if another screen will plausibly use them.
3. **Data.** Add or reuse a hook in `src/data/` (real `api()` branch + demo branch) typed with `contract.ts`. No JSON imports; no hardcoded numbers that exist in the data.
4. **Create `src/screens/<Name>.tsx`** exporting `function <Name>()`, wrapped in `<PageShell>` (set `maxWidth` per DESIGN.md); `today` comes from `useSession()`. Add `<Route path="..." element={<Name />} />` in `App.tsx` above the `*` route. Use real elements: one `<h1>`, `<section aria-labelledby>`, `<button>`, `<a>`/`Link`, `<label>` + `<input>`.
5. **Build every state**, not only the drawn one (INTERACTIONS "Empty, loading and error states"):
   - Loading: keep the card shape, grey `.skeleton` bars (1.4s pulse, no spinners).
   - Empty: use the exact empty copy from INTERACTIONS (for example "You're all caught up.").
   - Error: inline line in `warn-text` + `.sm` ghost "Try again"; never raw error text.
   - Buttons that do work: `useAction` (lock, "-ing" label, then opposite action).
   - Keyboard: every control reachable by Tab, visible focus ring (the `:focus-visible` rule in `base.css` covers `.pill .tab .iconbtn .chk .tog`; add the class or the same outline for new controls), Enter/Space work, Esc closes modals and drawers, tooltips show on focus.
   - ARIA: `aria-label` on icon-only buttons and charts (charts read their full data), `aria-current`, `aria-selected`, `aria-pressed`, `aria-expanded`, `aria-live="polite"` for live progress, `role="status"` for result lines.
6. **Screenshot.** Add the route to `SCREENS` in `tests/screens.spec.ts` (`'/plan': '04-plan'`). Run `npx playwright test`, open `tests/shots/<name>.png` and compare it with the mock-up PNG at 1440x900 (full page, 2x): layout, spacing, colour, type. Text rendering differs slightly because the PNGs were rendered with Inter; layout drift is not acceptable. Fix and repeat.
7. **Interaction tests.** Add `tests/<screen>.spec.ts` (copy the style of `tests/home.spec.ts`): use `getByRole` and visible names, cover each interaction listed in INTERACTIONS for the screen, and one keyboard path.
8. **Run everything:** typecheck, `npm run build`, `npm test` (design guard), `npx oxlint`, `npx playwright test`. Fix what the design guard prints; do not widen its allowlist.
9. **Definition of done** (from `design/CLAUDE.md`): the 1440x900 screenshot matches the PNG; all interactions and states from INTERACTIONS.md work, including keyboard; no console errors (the screenshot test fails on them); Lighthouse accessibility score of at least 95.
10. Update the status table in this file (Status column) in the same commit.

## Hard rules

Violating a rule marked [enforced] fails `npm test` (and CI). The others are reviewed.

- **Tokens only [enforced for hex].** Colours, sizes, radii, shadows come from `design/tokens/tailwind-theme.css` and `base.css` variables. A hex colour not in the kit fails the guard. Never add a hex, font size, radius, shadow or gradient that is not in DESIGN.md.
- **System font only [enforced].** `font-family` must be `var(--font)` (or `var(--mono)` for admin traces and run ids, or `inherit`). No `@font-face`, no Google Fonts or other font hosts, no Inter, Geist or serif.
- **Only icons from `design/icons/` [partly enforced].** Use `<Icon name>`. Icon libraries are banned packages [enforced]. No emoji [enforced].
- **Buttons are pills.** Use `Button` / `LinkButton`. Exactly one `ink` (primary) button per card. `.sm` (36px) only inside rows on desktop.
- **Glass only on cards, the nav capsule and segmented controls.** Inside them, text, charts and controls are solid. Nothing else gets a shadow [enforced: only token shadows, the `glass` class, and the exact shadows in DESIGN.md; anything else must be `none`].
- **No gradients [enforced]** except the three radial page washes in `styles/base.css` and the calendar-event hatch (`repeating-linear-gradient(135deg, ...)`).
- **Red (`--warn`, `--warn-text`) only for things that need action:** Needs-you items, Crunch weeks, overlap peaks, deadlines in the week grid, moved exams, destructive actions. Not for decoration, not for errors that need no action.
- **Words before numbers:** "On track · 0.82", "Crunch week", "31.5 h". Every derived number links to or explains its source. Status is never colour alone.
- **Status vocabulary (exact, DESIGN.md section 8):** Studying, Not started, Date changed, Done, Needs your answer, Plan updated, Held for review; Strong, On track, Needs attention; Light, Normal, Heavy, Crunch; Calm, Busy, Overlap. Do not invent synonyms. Sentence case. Times "11:59 pm", dates "Fri Dec 11", hours "31.5 h", confidence "0.75", grades "84.6%".
- **No overdue lists, no guilt copy.** A missed block quietly moves or drops with a one-line note ("Moved Tuesday's Stats block to Thursday."). Never "You missed…".
- **44px touch targets**; text inputs 16px; every input has a visible `<label>`.
- **Focus ring:** `outline: 2px solid var(--focus); outline-offset: 3px` on `:focus-visible` (already in `base.css` for the shared classes).
- **Reduced motion:** transitions use the timings in DESIGN.md and are disabled by the `prefers-reduced-motion` rule in `base.css`. Do not add animation that escapes that rule.
- **No chart library [enforced].** Charts are divs and CSS with an `aria-label` that reads the data.
- **No styled UI kit [enforced]** (MUI, Chakra, Ant, Bootstrap, Mantine, shadcn default theme, DaisyUI, ...). Radix primitives only, styled with our classes. No animation libraries [enforced].
- **Also enforced:** every `<img>` has `alt`; every element with class `iconbtn` has `aria-label` (or `aria-labelledby`).

### The design guard (`tests/unit/design-rules.test.ts`)

It scans `src/**/*.{ts,tsx,js,jsx,css,svg}`, `index.html` and `package.json`. Each failure prints file, line, rule and how to fix. Fix the code. Do not add colours to the allowlist (it is built from `design/tokens/tailwind-theme.css` and `design/DESIGN.md`, so add a colour there, in the design docs, first). For a real, justified exception put a comment on the line: `design-rules-allow: <reason>` (a reason is required; at most 5 in the whole codebase; the test prints the count). The checker has its own tests in the same file; if you change `checker.ts`, add a bad and a good snippet.

## When the design does not cover something

Do not invent. Find the closest existing pattern in DESIGN.md (a card, a well, a row, a badge, a pill) and extend it using existing tokens. Never create a new hex value. In the **same change**, add the new pattern to `design/DESIGN.md` (components section, with sizes and tokens) and, if it has behaviour or states, to `design/INTERACTIONS.md`, so the next session builds it the same way. Mention it in the commit message. If a new colour seems unavoidable, stop and ask the team.
