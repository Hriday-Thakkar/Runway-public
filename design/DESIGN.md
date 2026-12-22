---
version: 1.0
name: Runway
description: >-
  Runway is a web app that plans study time for college students from their Canvas, calendar and school email.
  The interface is calm and light. It uses Meta's commerce design language (white and cool-grey surfaces, near-black
  text, pill buttons, 24px cards, one cobalt accent) with an iOS-style "liquid glass" layer: frosted translucent
  panels floating over a pale, low-saturation backdrop. Neutral almost everywhere; one reserved red for things
  that truly need the student's action.

colors:
  # Page
  backdrop: "#eef2f6"            # page background color under the washes
  backdrop-plain: "#f1f4f7"      # use when washes are turned off
  wash-blue: "#dce6f4"           # radial wash, top-left
  wash-mint: "#e2eee8"           # radial wash, top-right
  wash-lilac: "#e8e5f2"          # radial wash, bottom
  # Text
  ink-deep: "#0a1317"            # headings, primary button, active tab, checked controls
  ink: "#1c1e21"                 # body text
  charcoal: "#444950"            # secondary body text, pressed primary button
  steel: "#5d6c7b"               # meta text, captions, labels
  stone: "#8595a4"               # completed / disabled text, past items
  # Lines and soft fills
  hairline: "#ced0d4"            # input borders, inactive toggle track
  hairline-soft: "#dee3e9"       # avatar background, disabled button, Light band
  divider: "rgba(10,19,23,0.07)" # row and section dividers inside cards
  # Accent
  primary: "#0064e0"             # links, goal tick, info accents. Never a large fill.
  primary-deep: "#0457cb"        # link hover, pressed blue button, info badge text
  focus: "#1876f2"               # focus ring
  # Reserved warning (the ONLY alarm color)
  warn: "#e41e3f"                # dots, Crunch bars, notification count, overlap peaks
  warn-text: "#b3112e"           # warning text on light surfaces
  warn-tint: "#fde8ec"           # warning badge / chip background
  # Status tints (badge background / text)
  info-tint: "#e6f0fc"
  info-text: "#0457cb"
  attention-dot: "#f2a918"
  attention-tint: "#fdf1d6"
  attention-text: "#7a4f00"
  success: "#31a24c"
  success-tint: "#e7f5ea"
  success-text: "#1e6b31"
  neutral-tint: "rgba(10,19,23,0.06)"
  neutral-text: "#444950"
  # Busyness scale (bars, strips)
  busy-light: "#dee3e9"
  busy-normal: "#b9c4d1"
  busy-heavy: "#5d6c7b"
  busy-crunch: "#e41e3f"
  # Class identity (dots, prep bars, due tiles, block edges only)
  class-stat: "#0064e0"
  class-engl: "#a121ce"
  class-math: "#31a24c"
  class-cs: "#5d6c7b"
  class-econ: "#f2a918"

typography:
  font-family: "-apple-system, BlinkMacSystemFont, 'SF Pro Text', 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"
  font-family-mono: "ui-monospace, SFMono-Regular, Menlo, monospace"   # admin traces only
  display:        { fontSize: 44px, fontWeight: 600, lineHeight: 1.15, letterSpacing: -0.9px }   # Home greeting
  page-title:     { fontSize: 36px, fontWeight: 600, lineHeight: 1.2,  letterSpacing: -0.7px }   # every other page H1
  headline:       { fontSize: 26px, fontWeight: 600, lineHeight: 1.25, letterSpacing: -0.5px }   # chart/brief headline
  section-title:  { fontSize: 22px, fontWeight: 600, lineHeight: 1.3,  letterSpacing: -0.4px }   # card H2
  card-title-lg:  { fontSize: 24px, fontWeight: 600, lineHeight: 1.25, letterSpacing: -0.4px }   # change card title
  subsection:     { fontSize: 18px, fontWeight: 600, lineHeight: 1.3 }                           # drawer / panel title
  figure-xl:      { fontSize: 56px, fontWeight: 600, lineHeight: 1,    letterSpacing: -1.2px }   # grade on class page
  figure-lg:      { fontSize: 48px, fontWeight: 600, lineHeight: 1,    letterSpacing: -1px }     # grade on class card
  figure-md:      { fontSize: 40px, fontWeight: 600, lineHeight: 1.15, letterSpacing: -0.8px }   # stat number
  figure-sm:      { fontSize: 22px, fontWeight: 600 }                                            # secondary stat
  body-lg:        { fontSize: 18px, fontWeight: 400, lineHeight: 1.44 }                          # hero subline
  body:           { fontSize: 16px, fontWeight: 400, lineHeight: 1.5,  letterSpacing: -0.16px }
  body-strong:    { fontSize: 16px, fontWeight: 600, lineHeight: 1.5,  letterSpacing: -0.16px }  # row titles
  body-sm:        { fontSize: 15px, fontWeight: 400, lineHeight: 1.5 }
  meta:           { fontSize: 14px, fontWeight: 400, lineHeight: 1.43, color: steel }
  meta-strong:    { fontSize: 14px, fontWeight: 700, color: steel }                              # date eyebrows
  label:          { fontSize: 13px, fontWeight: 400, color: steel }                              # chart labels, hints
  caption:        { fontSize: 12px, fontWeight: 700, letterSpacing: 0.02em, color: steel }       # "Planned this week"
  button:         { fontSize: 14px, fontWeight: 700, letterSpacing: -0.14px }
  button-sm:      { fontSize: 13px, fontWeight: 700, letterSpacing: -0.14px }
  badge:          { fontSize: 12px, fontWeight: 700 }
  numbers: "font-variant-numeric: tabular-nums on every number, time, date and percentage"

rounded:
  xs: 2px        # goal tick
  sm: 8px        # inputs
  md: 10px       # week-grid study blocks, calendar event blocks
  lg: 12px       # textarea, prep bars, due tiles, tooltips, progress bars in plan
  xl: 14px       # date tile, busyness bars, inline notes
  well: 16px     # inner wells, list rows, quote blocks
  card: 24px     # every glass card
  pill: 100px    # buttons, tabs, badges, chips, nav capsule, segmented controls
  circle: 50%    # icon buttons, avatar, dots, checkbox

spacing:
  base: 4px
  scale: [4, 6, 8, 10, 12, 14, 16, 20, 24, 28, 32, 40, 48, 56, 72]
  page-padding: "20px 40px 72px"
  page-max-width: 1280px        # 1120px for Connect and Supporter summary, 1040px for Notifications
  section-gap: 28px             # vertical gap between top-level blocks (Home uses 32px)
  grid-gap: 16px                # between cards in a grid (20px between paired large cards)
  card-padding: 24px            # 28px for hero / feature cards, 22px for class cards
  row-padding: "12px 8px"       # list rows inside a card whose own padding is "24px 16px 16px"

elevation:
  glass:
    background: "rgba(255,255,255,0.64)"
    backdrop-filter: "blur(28px) saturate(170%)"
    border: "1px solid rgba(255,255,255,0.75)"
    box-shadow: "inset 0 1px 0 rgba(255,255,255,0.95), 0 0 0 1px rgba(10,19,23,0.05), 0 12px 32px -14px rgba(10,19,23,0.14)"
    border-radius: 24px
    fallback-background: "rgba(255,255,255,0.92)"   # when backdrop-filter is unsupported
  well:
    background: "rgba(255,255,255,0.7)"
    border: "1px solid rgba(10,19,23,0.06)"
    border-radius: 16px
  tooltip:
    background: "#0a1317"
    color: "#ffffff"
    box-shadow: "0 8px 24px rgba(10,19,23,0.25)"
  due-tile: "0 4px 12px -6px {class color}"
  # No other shadows anywhere. No gradients except the page washes.

motion:
  press: "transform: scale(0.97), 120ms ease"          # pill buttons
  press-icon: "transform: scale(0.94), 120ms ease"     # icon buttons
  press-check: "transform: scale(0.9), 120ms ease"     # checkbox
  color: "background-color / border-color 160ms ease"  # tabs, buttons, toggles
  row-hover: "background-color 140ms ease"
  toggle-knob: "transform 160ms ease"
  bar-move: "left / width / height 300ms ease"          # prep bars and overlap bars when confidence changes
  progress: "width 400ms ease"
  reduced-motion: "@media (prefers-reduced-motion: reduce) → transition: none on all of the above"
---

# Runway design system

This file is the source of truth for Runway's UI. Build every screen from these tokens and components. Do not invent new colors, sizes, radii or shadows. If something is missing, extend the closest existing pattern and add it here.

Reference mock-ups: `mockups/png/{student,supporter,admin}/*.png` (pixel reference at 1440px wide, 2×) and `mockups/html/...` (exact markup and CSS for each screen). Behaviors and unseen states: `INTERACTIONS.md`. Icons: `icons/`. Tokens: `tokens/`. Fixtures: `data/demo-data.json`. When this file and a mock-up disagree, this file wins.

## 1. Principles (apply to every screen)

1. **Every number has a reason one click away.** A confidence label, start date, busy week or plan change always links to "why", with a quote from the source (syllabus, announcement, feedback) when one exists.
2. **Show what's next, not everything.** Today and this week come first. The full term sits behind a click. Never dump the whole term on Home.
3. **No pile-up of red overdue items.** A missed block quietly moves or drops, with a one-line note ("Moved Tuesday's Stats block to Thursday."). There is no overdue list anywhere.
4. **Words before numbers.** Lead with the word ("Crunch week", "On track", "Start Stats today"); put the number (0.72, 31.5 h, score 65) smaller, after or under it.
5. **Calm colors, red reserved.** Neutral everywhere. `warn` (#e41e3f) appears only for: things that need the student's answer, Crunch weeks, overlap peaks, a moved exam, deadlines inside the week grid, and destructive actions. Never for decoration.
6. **Glass is for containers, not content.** Cards, the nav and segmented controls are glass. Text, charts and controls inside them are solid.
7. **Plain English labels.** No metaphors in functional labels (no "Boarding", "Gate change", "Final call").

## 2. Page shell

### Backdrop
Apply to the root element of every page:

```css
background-color: #eef2f6;
background-image:
  radial-gradient(55% 45% at 8% 0%,   #dce6f4 0%, rgba(238,242,246,0) 70%),
  radial-gradient(45% 40% at 96% 12%, #e2eee8 0%, rgba(238,242,246,0) 70%),
  radial-gradient(55% 45% at 70% 100%, #e8e5f2 0%, rgba(238,242,246,0) 70%);
```

A user setting may switch to plain `#f1f4f7`. Nothing else on the page uses a gradient.

### Content column
- `max-width: 1280px; margin: 0 auto; padding: 20px 40px 72px; display: flex; flex-direction: column; gap: 28px;`
- Narrower pages: Connect and Supporter summary 1120px, Notifications 1040px, Study Buddy conversation 860px (inside the 1280px column).

### Base text
`color: #1c1e21; font: 16px/1.5 <font-family>; letter-spacing: -0.16px; -webkit-font-smoothing: antialiased;`

## 3. Components

### 3.1 Top navigation (floating glass capsule)
- Element: `<nav aria-label="Main">` with `.glass` and `border-radius: 100px; padding: 8px 8px 8px 20px; display: flex; align-items: center; gap: 6px; flex-wrap: wrap;`
- Left: logo mark (26px circle, `ink-deep` fill, white dashed vertical line with four small white dots, top two at 55% opacity) + wordmark "Runway" (17px / 700 / -0.3px), then 12px gap.
- Tabs (student): Home, Plan, Classes, Study Buddy. Use `.tab`.
- Right cluster, in order: sync status, notification bell, avatar.
  - Sync status: green check icon (`success`) + "Synced 12 min ago" (14px, `steel`). If the Canvas session expired, replace with "Log into Canvas" as a link. Never show a "Sync now" requirement. While a sync runs: `sync.svg` in `steel` + "Syncing…". The two states that need the student are links to `/connect`, 14px/700 with the `.textlink` 44px target: "Log into Canvas" in `warn-text` (it needs action) and "Install the extension" in `primary` (S5, from `me.sync.state`).
  - Bell: `.iconbtn` 44×44 with a count badge at top-right: 20px min size, `warn` background, white 12px/700 text, 2px white border. Count = unresolved items in "Needs you" (an open question, or a change nobody has acted on yet); hidden at 0. Active state (on Notifications): `ink-deep` background, white icon, `aria-current="page"`.
  - Avatar: 44px circle, `hairline-soft` background, initials 14px/700 `ink-deep`. It links to Settings. Active state (on Settings): `ink-deep` background, white text.
- Supporter and Admin navs use the same capsule with a neutral badge after the wordmark ("Supporter view", "Admin").

### 3.2 Tab (`.tab`)
`height: 40px; padding: 0 16px; border-radius: 100px; font: 700 14px; letter-spacing: -0.14px; color: #1c1e21;`
- Hover: `background: rgba(10,19,23,0.05)`.
- Active: `background: #0a1317; color: #fff;` and `aria-current="page"` (or `aria-selected="true"` inside a tablist).

### 3.3 Segmented control
A glass capsule containing tabs: `.glass` + `display: inline-flex; padding: 4px; gap: 2px; border-radius: 100px;`. Used for Week/Term, Day by day/At a glance, week pickers, Needs you/Updates.

### 3.4 Buttons (always pills)
Base `.pill`: `min-height: 44px; padding: 0 22px; border-radius: 100px; font: 700 14px; letter-spacing: -0.14px; display: inline-flex; align-items: center; gap: 8px; transition: transform 120ms, background-color 160ms, border-color 160ms;` Pressed: `transform: scale(0.97)`.

| Variant | Background | Text | Border | Pressed | Use |
|---|---|---|---|---|---|
| `p-ink` (primary) | `#0a1317` | `#fff` | 2px `#0a1317` | bg+border `#444950` | One main action per card: "Start 10:00 study block", "Yes, it moved", "Apply", "Create code" |
| `p-ghost` (secondary) | `rgba(255,255,255,0.55)` | `#0a1317` | 2px `rgba(10,19,23,0.12)` (hover 0.26) | scale | Second action: "Open plan", "Undo plan", "No", "Revoke" |
| `p-link` (tertiary) | transparent | `#0064e0` | 2px transparent; padding 0 12px | scale | "See announcement", "Revert the date too…", "Reset" |
| `p-blue` | `#0064e0` | `#fff` | 2px `#0064e0` | `#0457cb` | Reserved. Not used in current screens. |
| `p-dis` (disabled) | `#dee3e9` | `#5d6c7b` | 2px `#dee3e9` | none | Disabled state, with `disabled` and `aria-disabled` |

- Small size `.sm`: `min-height: 36px; padding: 0 16px; font-size: 13px;` for inline rows, chips that act, and banners.
- Destructive: `p-ghost` with `color: #b3112e; border-color: rgba(228,30,63,0.3)` ("Delete everything…").
- Labels say exactly what happens: "Undo plan, keep new date", "Move it", "Keep today as is".
- Long-running actions lock the button and change its label ("Undoing…"). A second press does nothing.

### 3.5 Icon button (`.iconbtn`)
`44×44; border-radius: 50%; background: rgba(255,255,255,0.6); border: 1px solid rgba(10,19,23,0.08); color: #1c1e21;` Pressed `scale(0.94)`. Icons are 18px line icons with `stroke-width: 1.7`, round caps. Always add an `aria-label`.

### 3.6 Focus
`outline: 2px solid #1876f2; outline-offset: 3px;` on `:focus-visible` for pills, tabs, icon buttons, checkboxes and toggles. Week-grid blocks show focus as `box-shadow: 0 0 0 2px #0a1317`.

### 3.7 Glass card
`.glass` (see elevation). Padding 24px by default, 28px for feature cards (busyness chart, change card, confidence), 22px for class cards. Cards with lists use `padding: 24px 16px 16px` so rows can carry their own 8px side padding and full-width hover.

### 3.8 Well
`.well` (see elevation). Used inside glass cards for quotes, proposals, selected-week detail, history entries and topic blocks. Padding 16–22px.

### 3.9 Badge (status pill)
`display: inline-flex; align-items: center; gap: 6px; height: 26px; padding: 0 11px; border-radius: 100px; font: 700 12px;` May include an 8px dot.

| Meaning | Background | Text | Dot |
|---|---|---|---|
| Studying / On track / info | `#e6f0fc` | `#0457cb` | none |
| Not started / neutral | `rgba(10,19,23,0.06)` | `#444950` | none (or hollow ring) |
| Date changed / Needs your answer | `#fdf1d6` | `#7a4f00` | `#f2a918` |
| Needs attention / Crunch / Held | `#fde8ec` | `#b3112e` | none |
| Strong / Plan updated / Done | `#e7f5ea` | `#1e6b31` | none |

### 3.10 Dot
`8×8px circle` (10px in banners and class cards). Class dots use class colors. Warning dots use `warn`.

### 3.11 List row (`.row`)
`border-radius: 16px; padding: 12px 8px; transition: background-color 140ms;` Hover `background: rgba(255,255,255,0.65)`. Whole row is the link target. Rows separated by spacing or a 1px `divider` line inset 16–18px.

### 3.12 Date tile
`52×52px; border-radius: 14px; background: rgba(255,255,255,0.8); border: 1px solid rgba(10,19,23,0.06);` Weekday 11px/700 uppercase (`warn` for items due this week, `steel` otherwise), day number 20px/600 `ink-deep`.

### 3.13 Grade progress bar
- Track: `height: 6px` (8px on the class page); `border-radius: 100px; background: rgba(10,19,23,0.08)`.
- Fill: `ink-deep` normally, `warn` (#e41e3f) when the class is "Needs attention".
- Goal tick: `2px × 14px` (16px on class page), `border-radius: 2px`, `background: #0064e0`, `top: -4px`.
- Scale is **70% → 100%**: `width = (grade − 70) / 30 × 100%`. Goal position uses the same formula.
- Caption under it: "Goal AB · 88%" (13px `steel`); when short, append "· 5.9 points short".

### 3.14 Checkbox (`.chk`)
`24×24 circle; border: 2px solid #b8c0c9; background: #fff;` Checked: `background + border #0a1317`, white 14px check icon. Pressed `scale(0.9)`. The checked row's title becomes `stone` with `line-through`. Use `<button aria-pressed>`.

### 3.15 Toggle (`.tog`)
Track `44×26px; border-radius: 100px; padding: 3px;` off `#ced0d4`, on `#0a1317`. Knob `20×20` white circle, `box-shadow: 0 1px 3px rgba(10,19,23,0.25)`, `translateX(18px)` when on. Use `role="switch"` and `aria-checked`.

### 3.16 Inputs
- Text input: `height: 44px; border-radius: 8px; border: 1px solid #ced0d4; padding: 0 12px; font-size: 16px; background: #fff;` Always paired with a visible `<label>` (14px/700 `ink-deep`).
- Error: border `1px solid var(--warn)`, `aria-invalid="true"`, and the line under the field (14px `warn-text`) linked by `aria-describedby`. Hint under the field: 13px `steel` ("At least 8 characters."). Focus: the standard ring. Built as `.input` in `base.css` and `components/ui/TextField.tsx`.
- Textarea: same, `border-radius: 12px; padding: 10px 12px;`
- Range slider: `accent-color: #0a1317; width: 100%; height: 28px;`
- Chat composer: glass capsule (`border-radius: 100px; padding: 6px 6px 6px 22px`) with a borderless 16px input and a 44px `ink-deep` send icon button.

### 3.17 Quote block (evidence)
Well style: `padding: 14px 18px; border-radius: 16px; background: rgba(255,255,255,0.7); border: 1px solid rgba(10,19,23,0.06); font-size: 15px;` Quote in curly quotes, then the source on its own line (13px `steel`): "Prof. Dana Lee · STAT 301 · Canvas announcement". Never use a colored left border.

### 3.18 Source chip
`height: 28px; padding: 0 12px; border-radius: 100px; background: rgba(255,255,255,0.75); border: 1px solid rgba(10,19,23,0.08); font: 600 13px;` with a 12px document icon. Examples: "Syllabus p.3", "Announcement Nov 20". Data chips in the supporter brief use height 24px, 12px/700, `#444950`.

### 3.19 Tooltip
`background: #0a1317; color: #fff; border-radius: 12px; padding: 10px 12px; font-size: 13px; line-height: 1.4; width: 220px;` Shown on hover and keyboard focus. Starts with "**Why:**".

### 3.20 Needs-you item
Shown only when something needs the student. Each item is a row: 10px `warn` dot, title (16px/600 `ink-deep`) with a one-line meta (14px `steel`), and `.sm` buttons on the right. Multiple items share one glass card, separated by a 1px divider.

### 3.21 Change card (logbook)
Glass, padding 26–28px:
1. Header row: title (22px section-title) + timestamp (14px `steel`, right).
2. Quote block with source.
3. "**What I changed:** …" sentence (15px).
4. Optional status note after undo (well-like, `rgba(10,19,23,0.05)`, 14px `#444950`).
5. Actions: `p-ghost` "Undo plan", `p-ghost` "Undo date too…", `p-link` "See full announcement".

After undo: the changed sentence turns `stone` with `line-through`, and the primary action becomes "Redo plan".

Unsure version: "I'm 48% sure this moves Quiz 8. **Nothing has changed yet.** Your plan still prepares for Thu Dec 3." with `p-ink` "Yes, it moved" and `p-ghost` "No". After answering, show the result line plus a "Change answer" text button.

Reverted state: the changed sentence stays struck through, the note reads "Date and plan reverted. Midterm 2 is back on Wed Dec 9.", and the only state action is `p-ghost` "Redo (use Dec 11 again)". AI unavailable: a neutral "Basic update" badge and the 14px `steel` line "Explanation will appear when Runway's AI is back." sit under the header; numbers still show. The "Keep the old date?" modal shows the quote, then "Old date: **Wed Dec 9** · New date: **Fri Dec 11**" (15px), then the two buttons. Built as `frontend/src/components/ChangeCard.tsx`.

### 3.22 Side drawer (added with 05 Notifications)
Extends the Modal pattern for reading a source in place. Glass card pinned to the right edge: `position: fixed; top: 16px; right: 16px; bottom: 16px; width: min(440px, 100vw - 32px); padding: 28px; gap: 16px;` background `rgba(255,255,255,0.92)`, over the modal scrim `rgba(10,19,23,0.25)`, scrolls inside. Header: title (22px section title, wraps) and a `.iconbtn` close button (`close` icon, `aria-label="Close"`). Body: the quote block (§3.17) or the explanation text, then a 14px `steel` meta line. Built as `components/ui/Drawer.tsx` (Radix Dialog).

### 3.23 Updates row (added with 05 Notifications)
Rows inside one glass card (`padding: 8px 12px`). Each row is a `.row`: `padding: 16px 14px; gap: 16px;` divided by `1px solid rgba(10,19,23,0.08)`. Left: title (17px/600 `ink-deep`, an `h3`) with an optional neutral badge ("Held for review", "Basic update"), then the explanation (15px `charcoal`). Right: `.sm p-ghost` action ("Read it", "Open plan", "Undo"/"Redo"), then the timestamp (14px `steel`, right-aligned, min 104px). Built as `components/UpdatesList.tsx`.
Change rows (added Dec 10) also show the card's `revert_date` action as a `.sm` ghost pill: "Bring it back…" when the change cancelled the item (title ends "cancelled"), otherwise "Undo date too…". It opens the same confirm `Modal` as the change card: "Bring back Final Exam?" / "Final Exam would be due again on Wed Dec 16, and your plan would make room for it.", ink "Yes, bring it back" ("Bringing it back…"), ghost "Keep it cancelled" (for a date: "Keep the old date?", "Yes, keep Dec 9", "Keep Dec 11"). A reverted cancellation reads "Brought back. It's due again and in your plan."; `redo_all` shows as "Redo".

### 3.24 Tab count (segmented control)
Inside a `.tab`, after the label and one space: the Needs-you count is a 20px `warn` pill with white 12px/700 tabular digits (hidden at 0); other counts are muted 13px tabular digits at 70% opacity. Built as `TabCount` in `components/ui/Tabs.tsx` with `SegmentedList` (§3.3 on Radix Tabs).

### 3.25 Segmented toggle (added with 04 Plan)
§3.3 when the choice switches what one region shows rather than a set of tab panels (Plan's Week / Term): the same glass capsule of `.tab` buttons, but as `role="group"` with an `aria-label`, each button `aria-pressed` and `data-state="active"` when chosen. Built as `SegmentedToggle` in `components/ui/Tabs.tsx`.

### 3.26 Block drawer (added with 04 Plan)
The side drawer (§3.22) for a study block. Title "ENGL · Essay 3 argument"; meta line with the class dot and "Mon Nov 30, 10:00 am – 12:00 pm" (14px `steel`, "· Done" appended when done). Sections with `.cap` headings: "What to study" (what + "for {item}, due {date} at {time}."), "Why it's here" (the Why text or the Basic line), "Linked material" (only when there is some). Actions: `p-ink` "Mark done" / "Mark not done" and `p-ghost` "Skip and re-plan" ("Re-planning…"). Built as `components/BlockDrawer.tsx`. Guards (QA1, the same rules as the plan API): a block on a later day keeps "Mark done" disabled with a `meta` line "You can mark it done on Tue Dec 1." (linked by `aria-describedby`); a done block has no "Skip and re-plan" and shows "Done blocks stay in your plan. Mark it not done to skip it."

### 3.27 Plan history aside (added with 04 Plan)
300px glass aside beside the grid (`padding: 22px 14px 14px`), titled **"Past changes"** and **closed by default** (QA1: open, it squeezed the grid so Sat and Sun scrolled out of view), toggled by the "Past changes" pill (`aria-expanded`, `aria-controls`), closed by its `.iconbtn` "Close past changes". Under 768px it stacks under the grid at full width. Rows: version (15px/700), when (13px `steel`), reason (14px `charcoal`); the current row sits in a white well with "Current plan" (13px/700 `success-text`), others get `.sm p-ghost` "Restore vN". Restore confirm (Modal): title "Restore v14?", description `Your plan goes back to v14: "{reason}" v15 stays in your history, so you can switch back.`, buttons `p-ink` "Restore v14" ("Restoring…") and `p-ghost` "Cancel". Built as `components/PlanHistory.tsx`.

### 3.28 Free time list (added with 04 Plan)
"See free time" (was "Add time back", renamed Dec 10: the list cannot add anything yet) opens a Modal "Free time this week", description "Open hours this week, from your plan and your calendar."; when the cut line ends "your daily limit." it adds "The cut work wasn't put here because the days before it is due already have your daily limit of study." Then one `.row` per open slot of an hour or more between 8 am and 10 pm ("Tue Dec 1, 8:00 am – 1:00 pm" left, "5 h" right in `steel` tabular digits), max height 260px scrolling, then `p-ink` "Done". Read-only for now: picking a slot needs a planner endpoint that does not exist yet.

### 3.29 Setup step card (added with 01 Connect)
A glass card, `border-radius: 20px; padding: 18px 20px; gap: 14px`, in a 3-column grid (`gap: 12px`) inside `<ol aria-label="Setup steps">`. Left a 32px circle, right the title (16px/600 `ink-deep`) over a `meta` line. States: **done** = `ink-deep` circle with the white check icon; **current** = white circle, 2px `ink-deep` border, the step number (700, tabular), the card gets `outline: 2px solid var(--ink-deep)` and `aria-current="step"`; **not started** = white circle, 2px `hairline` border, number in `steel`. Each title carries a screen-reader suffix (", done", ", current step", ", not started"). The setup nav (§3.1 variant `setup`, `aria-label="Setup"`) has only the wordmark and "Setting up for {name}" (`meta`). Built in `screens/Connect.tsx` and `NavCapsule variant="setup"`.

### 3.30 Pairing card (added with 01 Connect)
The left card before a device is paired (glass, padding 28, `gap: 20px`). No code yet: title "Pair your browser", one line of help (15px `charcoal`), `p-ink` "Get a pairing code" ("Getting a code…"). With a code: title "Type this code in the extension"; a well (`padding: 18px 22px`) with the code (36px/600, tabular, `letter-spacing: .08em`, `ink-deep`) over "Works once, until 9:22 am." (`meta`); a polite live line "Waiting for the extension… This page moves on by itself once it pairs."; `p-ghost` "Get a new code" (it becomes `p-ink` once the code has expired, when the code turns `stone` with `line-through` and the meta reads "This code expired."). Errors use the inline error line (INTERACTIONS "Action failed").

### 3.31 Sign-in card (added with Auth screens)
Signed-out pages (`/login`, `/register`) have no nav capsule: the page backdrop, then centred in the viewport the wordmark (`Logo` + "Runway", 20px/700) and one glass card `width: min(440px, 100%); padding: 28px; gap: 20px`. Card: h1 in the headline size (26px/600), a 15px `charcoal` subline, the text fields (§3.16) 16px apart, a form-level error line (14px `warn-text`, `role="alert"`) when the server refuses, then one `p-ink` submit ("Sign in" / "Create account", busy "Signing in…" / "Creating your account…"). Under the card, 15px `charcoal` "New to Runway?" + `p-link` "Create an account" (or "Already have an account?" + "Sign in"). "You're signed out." shows as a well above the form after signing out. If the API cannot be reached at all, the same card holds "Couldn't reach Runway" (22px), one calm line and `.sm p-ghost` "Try again". Built as `components/AuthCard.tsx` and `components/AuthGate.tsx`.

### 3.32 Account card (added with Auth screens)
Glass card (`padding: 28px`), one row: 52px initials circle (`hairline-soft`, 16px/700), "Account" (h2) over "Signed in as Maya Okafor · Student" (15px `charcoal`), and `p-ghost` "Sign out" ("Signing out…") on the right. Sits under Settings → Connections (F7). Built as `components/AccountCard.tsx`.

### 3.33 Classes list (added with 03 Class page)
`/classes` has no mock-up: page title "Classes", a 16px `charcoal` subline ("Your 5 classes this term. …"), then Home's class cards (§3.10, `ClassCard`) in a `repeat(auto-fill, minmax(260px, 1fr))` grid, gap 16. Built as `screens/Classes.tsx`.

### 3.34 Source link and source drawer (added with 03 Class page)
The source at the right of a Why row is a text button (`.srclink`: 13px/700 `primary`, no background, right-aligned, hit area grown to 44px with a transparent `::after`, standard focus ring) labelled "{source}: open the source". It opens the side drawer (§3.22) titled with the source ("Midterm 2 date change"): the quote block with the source text in curly quotes, the part Runway used wrapped in `<mark>` (`background: rgba(0,100,224,0.07)`, `ink-deep`, 600, radius 4, padding 0 2px), the meta line as the `cite`, then "The highlighted part is what Runway used." (14px `steel`). Built as `components/WhyList.tsx` and `components/SourceDocDrawer.tsx`.

### 3.35 Confidence card and confirm (added with 03 Class page)
As in §6 03: native `<input type="range">` 0–100 (`.range`: `accent-color: #0a1317`, height 28px, focus ring), shown as 0.00–1.00, `aria-valuetext` "0.85, from 0 not sure to 1 very sure". Before the student has answered, the sentence reads "Runway thinks 0.68. Move the slider to say how sure you feel." A `role="status"` line under it says "Saving…", "Saved. Planning uses 0.80." or the error line. The confirm modal (Modal, §3.15) is titled "Use 0.81 for STAT 301?", describes both values and the middle, lists Runway's top two "down" reasons in a well under a `.cap` "Why Runway is lower", then `p-ink` "Use 0.81" / `p-ghost` "Cancel". Built as `components/ConfidenceCard.tsx`.

### 3.36 Plan layout switch (added with 04b Week at a glance)
"Day by day" / "At a glance" are two pages (`/plan`, `/plan/glance`), so the §3.3 glass capsule holds two `.tab` links inside `<nav aria-label="Plan layout">`, the current one `aria-current="page"`. It sits first in the header controls on both pages, before the week arrows (§3.59) and Week / Term (04). The main nav keeps "Plan" active on both. Built as `components/PlanViewSwitch.tsx`.

### 3.37 Focused item line (added with 04b Week at a glance)
Selecting a prep bar opens Day by day at `/plan?item={assessment name}`. Blocks for other items fade to 35% opacity (they stay usable), and a quiet line under the header says "Showing 3 study blocks for STAT 301 Midterm 2. Others are faded." or, when the week has none, "No study blocks for MATH 340 Final this week. Its prep starts in a later week." (14px `steel`, `role="status"`), followed by a `.sm p-link` "Show all blocks" back to `/plan`.

### 3.38 What-if chips (added with 04b Week at a glance)
Confidence chips are `.pill.sm.p-ghost` buttons ("● STAT · On track"; the chip name is the course prefix, "COMP SCI"; when two classes share a prefix, both chips show their full code, "COMPSCI 620" and "COMPSCI 639", and the preview line uses the same name, added Dec 10). A changed chip gets a 2px `ink-deep` border and its accessible name adds "(yours is On track)". A `.sm p-link` "Reset" follows the chips once anything changed. Under the chips a 13px `steel` status line says "Preview only: STAT as Strong. Your real plan doesn't change."; if the preview call fails it says "Couldn't show that preview. Your plan didn't change. Try again." in `warn-text`, and the real view stays. The line is screen-reader-only while empty, so the card keeps its mock-up height. Built as `components/ConfidenceChips.tsx`.

### 3.39 Settings sub-nav (added with 07 Settings)
Settings has four pages, `/settings/connections`, `/settings/autonomy`, `/settings/sharing` and `/settings/privacy` (`/settings` opens Sharing, as the mock-up does). Left column 220px: `<nav aria-label="Settings">` holding the four `.tab` links stacked (gap 4, left-aligned, `aria-current="page"` on the current one, which gets the `.tab` active fill), top padding 56px so the first link lines up with the h1. Right column (gap 24): the h1 is the section name ("Sharing", "Privacy and data"), then that section's cards. Links, not tabs: each section has its own URL and Back works. Built in `screens/Settings.tsx`.

### 3.40 Toast (added with 07 Settings)
One `role="status"` live region, always in the page, fixed bottom centre (28px up; 88px under 768px, above the tab bar). `align="start"` (Settings only, QA1) puts it bottom-left in the empty 220px column under the sub-nav (max width 220px) so it doesn't cover the cards. A message shows in the `.tooltip` style (ink background, white 14px, max width 420px) for 4 seconds, then the region is empty again. Used only to confirm something the student just did ("Invite sent to {email}", "Invite link copied"); errors stay inline next to the control. Built as `components/ui/Toast.tsx`.

### 3.41 Radio pills (added with 07 Settings)
A Radix RadioGroup whose items are `.pill.sm`: the chosen one `p-ink` (`ink-deep` fill), the others `p-ghost`. One tab stop; arrow keys move and choose. The group carries an `aria-label` ("Relationship", "When something changes"). Built as `components/ui/RadioPills.tsx`.

### 3.42 Switch rows (added with 07 Settings)
A row: 15px/600 label and a 14px `charcoal` help line on the left, the Radix Switch (`.tog` + `.knob`, 44px target) on the right, `aria-label` = the label, `aria-describedby` = the help line. A warning that belongs to a switch ("Grades can feel like pressure…") is always visible in 14px `warn-text`, not only when the switch is on. Built as `components/ui/Switch.tsx`.

### 3.43 Typed delete confirm (added with 07 Settings)
`Modal` titled "Delete everything?", a line saying what goes and that it can't be undone, a text field "Type DELETE to confirm", then `p-ghost destructive` "Delete everything" (disabled until the field is exactly `DELETE`, case and spaces count) and `p-ink` "Keep my data" (the safe choice is the primary). Closing clears the field. Busy "Deleting…"; on failure an inline `warn-text` line "Couldn't delete your data. Nothing was deleted. Try again." The same modal shape (without the typed field) confirms Revoke ("Stop sharing with Mom?") and removing a paired browser.

### 3.44 Connections card (added with 07 Settings)
Glass card: h2 "Canvas", one 15px `charcoal` paragraph ("Runway reads canvas.wisc.edu through the browser extension on your computer. It never sees your Canvas password. Last sync Today 9:12 am."), the caption "PAIRED BROWSERS", one row per device (16px/600 name over 14px `steel` "Last seen {when}", `.sm p-ghost` "Remove" with `aria-label` "Remove {name}", confirm first), and `p-ghost` LinkButton "Pair a browser" to `/connect`. No device: "No browser is paired, so Runway can't read Canvas right now." The Account card (§3.32) follows it. Built as `components/settings/ConnectionsCard.tsx`.

### 3.45 Autonomy card (added with 07 Settings)
Glass card: h2 "When something changes", radio pills (§3.41) "Do it and tell me" / "Ask me first", and under them the help line for the chosen one ("When a date or grade changes, Runway updates your plan right away and leaves a card saying what changed and why…" / "Runway shows the change it would make and waits. Your plan only changes after you say yes."). Saves on change, no Save button; a `role="status"` line says "Saving…", then "Saved."; on failure the old choice comes back and the line says "Couldn't save. Your setting didn't change. Try again." Built as `components/settings/AutonomyCard.tsx`.

### 3.46 Supporter nav (added with 08 Supporter)
The supporter pages' glass capsule (`<nav aria-label="Supporter">`): the wordmark, a `badge--neutral` "Supporter view", then on the right `.sm p-ghost` "Sign out" ("Signing out…") and the 44px initials circle (`hairline-soft`, `role="img"` named for the supporter). No tabs and no bell: a supporter has the roster and one summary per student and changes nothing. Sign out sits in the nav because supporters have no Settings page (the mock-ups show only the initials). Built as `components/supporter/SupporterShell.tsx`.

### 3.47 Whole-card link (added with 08 Supporter)
A card that opens a page (the roster cards) is an `<article class="glass card-link-host">` whose heading holds the `<a class="card-link">`; the link's `::after` covers the card, so a click anywhere opens it while screen readers hear only the student's name. The focus ring is drawn on the card (`:has(.card-link:focus-visible)`), not on the name.

### 3.48 Inline data chip (added with 08 Supporter)
Inside AI-written sentences, the fact a sentence rests on sits next to it as a chip: `height: 24px; padding: 0 10px; border-radius: 100px; background: rgba(255,255,255,.75); border: 1px solid rgba(10,19,23,.08)`, 13px/600 `ink-deep`, inline with the text. The server writes `{0}`, `{1}` in the paragraph where `dataChips[i]` goes, and every chip is a checked number or date. Built in `components/supporter/HelpCard.tsx`.

### 3.49 Admin nav (added with 09 Admin)
The admin pages' glass capsule (`<nav aria-label="Admin">`): wordmark, `badge--neutral` "Admin", four `.tab` links (Runs `/admin`, Held `/admin/held`, Usage `/admin/usage`, Evals `/admin/evals`; the current one `aria-current="page"`), then on the right `badge--attention` "Example numbers" (only while the stats response says `example: true`) and `.sm p-ghost` "Sign out". Built as `components/admin/AdminShell.tsx`.

### 3.50 Usage bars (added with 09 Admin)
Usage by day is a row of vertical bars (one per day, `busy-heavy`, radius 8, height scaled to the busiest day, at most 140px) with the tokens above in 13px/600 and "Mon Nov 30 · $41" under it in 12px `steel`. Hand-built divs, like every chart. Built as `components/admin/UsageCard.tsx`.

### 3.51 Text link outside a sentence (added with the A11y pass)
"See all", "Open week" and the breadcrumb's "Classes" are `.textlink`: 700 `primary` text in an `inline-flex` box at least 44px tall (the text keeps its size; the box gives the target), underline on hover, standard focus ring. Links inside a sentence stay plain inline links.

### 3.52 Extension popup (added with C5, the Chrome extension)
Chrome's toolbar popup, `width: 360px`, built from plain HTML and CSS in `extension/static/` (no React; the values are copied from §11 and §3.16, no new tokens). Page backdrop with `padding: 16px; gap: 12px`: the wordmark (`logo.svg` + "Runway", 20px/700), one glass card (`padding: 20px; gap: 16px`) and a 13px `steel` trust line ("Read-only. Runway never sees your Canvas password, and nothing is posted to Canvas."). **Not paired:** h2-size title "Pair this browser", 15px `charcoal` "Type the code from the Connect page in Runway.", the text field "Pairing code" (§3.16, tabular, `letter-spacing: .08em`, upper case), a `<details>` "Addresses" (14px/700 `primary`, 44px tall) holding "Runway address" and "Canvas address", the form error line (14px `warn-text`, `role="alert"`), and one `p-ink` "Pair" ("Pairing…"). **Paired:** title "Connected", a status line (`aria-live="polite"`) of a badge and 14px `steel` text: `badge--success` with `check.svg` "Synced" + "12 min ago · 5 classes"; `badge--info` with `sync.svg` "Syncing" + "Reading canvas.wisc.edu…"; `badge--attention` "Log into Canvas" + a 15px `charcoal` line and a `p-ghost` link "Log into Canvas" to the Canvas login; `badge--attention` "Will retry" + one calm line; `badge--attention` "Allow access" + "Allow Runway to read canvas.wisc.edu so it can sync your classes." when Chrome has not granted the Canvas site (the primary button then reads "Allow access" instead of "Sync now", so the card keeps one `p-ink`). Under the status line, once the 15-minute announcement check has run, a 14px `steel` line "Checked announcements 4 min ago". Then `p-ink` "Sync now" (disabled, "Syncing…", while a sync runs) and `p-link` "Disconnect" (confirm first). Not-yet states use attention, never `warn`: nothing here needs action from the student except signing in to Canvas or allowing the Canvas site.

### 3.54 Demo badge and honest demo copy (added with QA1)
While the app runs on the in-memory demo (`LOCAL_ONLY` in `src/data/mode.ts`, true until S5), the nav capsule shows a `badge badge--neutral` "Demo · resets on reload" after the sync label (hidden under 768px with `.nav-sync`; `title` says other pages don't follow changes yet). Copy never claims the plan moved when it didn't: answers say "You said yes. Quiz 8 moved to Thu Dec 10. This demo doesn't change your plan yet."; a reverted date says "You kept Wed Dec 9 for Midterm 2. …" (Updates row: "You kept the old date."); saved settings say "Saved until you reload."; the invite toast says "Invite saved for {email}. This demo doesn't send email."; Home's moved-exam eyebrow adds "· demo date". When S5 flips `LOCAL_ONLY`, the original lines return. The red dot on a decision card shows only while it is `open` or `applied`.

### 3.55 Pending invite row (added with QA1)
Settings › Sharing, "People who can see your summary": a sent invite is a row under the supporters (same row grid; in place of the avatar a 44px empty circle with a `1px dashed var(--stone)` border) reading "{email or 'Invite link'} · {relationship}" and, in 14px `steel`, "Invited {Today 9:24 am} · will see {scopes} after they accept". No Revoke until it is accepted. Contract: `SharingResponse.pendingInvites` (api-contract §3.7).

### 3.53 Not-found page (added with QA1)
Any signed-in URL that matches no route renders `screens/NotFound.tsx`, not Home: the class page's not-found card (glass, `padding: 28px; gap: 10px`), h2-size `<h1>` "We couldn't find that page", `meta` "The link may be old or mistyped. Nothing in your plan changed." and `p-ink` "Go to Home". Page title "Page not found · Runway"; no nav tab is current. An unknown class keeps its own card ("We couldn't find that class") and its breadcrumb and title read "Class not found", never the slug in capitals.

### 3.59 Week arrows (added Dec 7, Hriday's request)
Plan (Day by day) and Week at a glance step through any week with the same control, `components/WeekStepper.tsx`: a §3.3 glass capsule (`role="group"`, `aria-label` "Week, Dec 7 – Dec 13") holding a 44px `.iconbtn` "Previous week" (the `chevron-right` icon mirrored with `scaleX(-1)`), the week's dates in 14px/700 `ink-deep` ("This week" when it is the current week, `aria-live="polite"`), and a 44px `.iconbtn` "Next week". When another week shows, a ghost pill "This week" follows the capsule. The week is kept in the address (`?week=YYYY-MM-DD`, a Monday); on Plan, this week drops the parameter. Plan's `h1` reads "This week" or "Week of Dec 7", and an empty other week says "Nothing is planned for this week." The Day by day / At a glance links (§3.36) carry `?week=`, so switching layout keeps the week. It replaces the 04b week pills, which only listed the weeks from this one on. Week / Term (§3.25) is unchanged; the arrows show only in the Week view.
### 3.60 Revision set card (added with RV1)
Class page, full width under the two columns and above "How sure do you feel": one glass card (`padding: 24px; gap: 14px`). Before a set: h2 "Revision set", `meta` "Practice questions for your next {code} exam or quiz, made from your course files. Each answer shows where it came from." and the card's one `p-ink` "Make a revision set" ("Making questions…" while it works). With a set: h2 "Practice for {exam}", `meta` "{Fri Dec 11} · {verified} of {requested} questions checked against your {code} files.", the button reads "Make a new set", and, when a file was left out, a `meta` line "1 file was left out because it read like instructions to an AI." Each question is a `.well` (`padding: 16px; gap: 10px`): 16px/600 `ink-deep` "{n}. {question}", then its four choices as `p-ghost` pills in a wrapping row (`role="group"` named by the question, `aria-pressed` on the picked one, the others disabled once one is picked). After a pick, a `role="status"` block: a badge, `success` "Right" or `neutral` "Not quite" (never `warn`: a wrong practice answer needs no action), the answer sentence (14px `charcoal`), the excerpt as a quote (14px `charcoal`) with the file name under it (13px `steel`, as in "What to study"), and for a wrong pick a `.sm` `p-link` "Try again". Errors use the card's 14px `warn-text` line (`role="alert"`) with the server's safe message.

## 4. Data visualization


### 3.61 Pick a time (added Dec 10)
The block drawer's third action, a ghost "Pick a time" (`aria-expanded`), next to "Skip and re-plan" (not on a done block). It opens a "Pick a new time" section under the buttons: `meta` "Free times this week that fit 2 h and end before it's due.", then one group per day (`role="group"`, `aria-label` "Wed Dec 2"; the date in 14px/600 `ink-deep`) of `.sm` ghost pills with start times ("10:30 am"; `aria-label` "Move to Wed Dec 2 at 10:30 am"), at most 8 a day. Times come from the block's week's free slots (`GET /api/plan/free-slots?week=`), every hour where the whole block fits and ends by the due time, from now on. Choosing one moves the block (`POST /api/plan/blocks/{id}/move`, "Moving…" on that pill, the others disabled), closes the drawer, and the quiet line says "Moved Monday's ENGL block to Wednesday at 10:30 am.". A refused time (409, e.g. over the daily study limit) shows the API's sentence plus "Pick another time." in `warn-text`; any other failure "Couldn't move the block. Your plan didn't change. Try again." No time left: "No free 2 h is left before it's due this week. Skip and re-plan looks further ahead."

### 3.63 Enter-a-code page (added Dec 10)
`/join` reuses the sign-in card (§3.31) unchanged: title "Enter a code from a student", the Code field (placeholder "K7QM4-XPA9R", no autocorrect), then the account fields when signed out. The Sign in page footer gets a second line, "Parent, advisor or tutor?" + `p-link` "Enter a student's code", wrapped under the first. Behaviour in INTERACTIONS 08c.

### 3.62 Canvas files card (added Dec 10)
One choice for every class: which Canvas files Runway may read. A glass card (padding 28, gap 14, like Autonomy §3.40) titled "Canvas files", with the 15px `charcoal` line "Choose what Runway may read from your classes. This applies to every class." Radio pills (§3.41, `aria-label` "Files Runway may read"): "Only the syllabus" (the default) and "Syllabus and course files", then a 15px `ink` line explaining the chosen one ("…It never opens your other course files." / "…It keeps only the text, never the file."). With course files chosen, a 14px/600 `ink-deep` label "Largest file it may download" and pills "2 MB", "5 MB", "10 MB", with a `meta` line "Larger files are skipped. Runway reads a few files at each sync, so a big class fills in over a day or two." Saves on change with Autonomy's status words, in an `aria-live="polite"` line (not `role="status"`, so the Connect page keeps one status region). Shown in Settings → Connections under the connections card, and on the Connect page under "What Runway can and can't do" (padding 24, h2 at 18px, and the line ends ", and you can change it in Settings."), so the choice is part of setup. Going back to "Only the syllabus" deletes the text kept from course files. The revision set card (§3.60), when a class has no files, adds a `meta` line "To use your slides and notes, let Runway read course files." with a `.sm` `p-link` "Change in Settings" to `/settings/connections`. Built as `components/settings/CanvasFilesCard.tsx` (`CanvasFilesCard`, `CanvasFilesSetup`).

### 3.57 From your syllabus card (added with A5)
A glass card (padding 28, gap 16) on the class page between the Why/Coming-up columns and the confidence card: `h2` "From your syllabus", then up to three `.well`s (padding 14/16) in an auto-fit grid (min 220px): **grade boundaries** (`.cap` "{code} grade boundaries"; rows letter and "93% and up", the student's own letter bold with " · you are here"; a `.meta` line "Your syllabus gave this scale." or "Your syllabus didn't give a scale, so Runway uses the standard one."), **How it is graded** (group and weight) and **Dates in the syllabus**. Under them a 14px `charcoal` line when a syllabus date differs from Canvas ("the syllabus says Fri Dec 11 and Canvas says Wed Dec 9. Runway keeps Canvas's date."; neutral, not red: nothing needs action), then **Policies** as quotes with the topic in bold. Footer: `.meta` "Read from STAT 301 Syllabus." and a `.sm` ghost "Paste a different syllabus". No syllabus read, held or empty: one 15px line saying so, then the paste form: label "Paste your {code} syllabus", a textarea (§3.16), a 13px `steel` hint, one `p-ink` "Read my syllabus" (disabled while empty, "Sending…" while it works) and, when replacing, a ghost "Cancel". A `role="status"` line gives "Saved. Runway is reading it; this page updates in a moment." or "Couldn't save your syllabus. Nothing changed. Try again." (the demo says "Saved. This demo doesn't read syllabi yet."). The class card (§3.10) gets one 13px `steel` line under the goal when a grade is known: "B · 1.4 points above the B line · 3.6 to AB (88%)", with " · your syllabus scale" when the class's own scale is used. Built as `components/SyllabusCard.tsx`, `lib/standing.ts`.

### 3.56 Real-data states on Home and Classes (added with S5)
With the real API a student can have no classes yet, a class Canvas has not graded, or a week with nothing due. Home and `/classes` use these, built from existing patterns:
- **Loading:** the header as two `.skeleton` bars (18px × 260, 44px × 50%), then four glass class-card skeletons (16px, 40px and 8px bars), in Home's class grid. `role="status"`, "Loading your week" / "Loading classes".
- **Error:** one glass card (padding 24): 15px `warn-text` line "Couldn't load your week. Try again." (`role="alert"`; Classes: "Couldn't load your classes. Try again.") and a `.sm` `p-ghost` "Try again". Never the server's text.
- **No classes yet:** a glass card (padding 24) under the header: 22px/600 "No classes yet", 15px `charcoal` "Pair a browser so Runway can read your classes from Canvas. Your plan appears after the first sync.", `p-ghost` "Pair a browser" to `/connect`. The Classes section is left out. On `/classes` the same card without the heading.
- **Class card with missing numbers** (§3.10): no letter when Canvas has none; "No grade yet" (16px `steel`) in place of the percent; no progress bar without both a grade and a goal; "No goal set" in place of the goal caption; no badge without a label; "Nothing due" when no work is left.
- **Class page with no rating** (§3.10 hero, added with S5b; reworded with G1): a class is scored on its first sync (against a default target until the student sets a goal, §3.58), so no rating means it has not been read yet. The hero shows "Not rated yet. Runway rates a class once it has read your grades from Canvas." (`meta`) in place of the label and confidence line; the Why list and the "How sure do you feel" card are left out, and Coming up moves to the wide column. The grade well follows the class card: "No grade yet" (18px `steel`) for a missing percent, no bar without a grade and a goal, "No goal set" for the caption.
- **Header words:** "Nothing is due this week." / "One thing is due this week." / "{Two} things are due this week."; "Everything is on track." only when there are classes. **Coming up** with nothing in two weeks: 15px `charcoal` "Nothing is due in the next two weeks." **This week:** the "Planned around" line only when the plan names something; "Coming weeks" only for Heavy or Crunch weeks.
- **What Runway changed** without a change card: the card is left out; "Also today" rows, if any, sit in their own glass card under a "Also today" caption.

### 3.58 Goal card (added with G1)
A glass card (padding 28) under the "From your syllabus" card (§3.57) and above the confidence card, built like the confidence card: two columns (`1fr` / `1.2fr`, one column under 768px). Left: `h2` "Set your goal for {code}" (or "Your goal for {code}" once one is set) and a 15px `charcoal` line. Right: a segmented control (§3.25 `SegmentedToggle`, `aria-label` "Goal for {code}") with one `aria-pressed` button per UW letter ("A", "AB", "B", "BC", "C"; letters only, so the capsule fits a 390px screen), a 14px `charcoal` line under it that says what the pick means, "AB means 88% or higher in the class." (words before numbers; the percents are the class's own letter boundaries when its syllabus gave a scale, §3.57, else UW's floors from the engine, shown once a letter is picked; a letter the scale does not have is not offered), then the card's one primary `p-ink` "Save goal" (disabled until a different letter is picked; "Saving…" while the request runs), then a 14px `steel` `role="status"` line: "Saved. {code} is now rated against your {letter} goal." (demo: "Saved until you reload."), or in `warn-text` "Couldn't save your goal. Nothing changed. Try again." Picking a letter does not save by itself, because saving re-rates the class and re-plans. Pills are 40px inside the capsule, as in §3.25; no new token.
### 4.1 Busyness scale
| Band | Score | Color |
|---|---|---|
| Light | 0–34 | `#dee3e9` |
| Normal | 35–59 | `#b9c4d1` |
| Heavy | 60–79 | `#5d6c7b` |
| Crunch | 80–100 | `#e41e3f` |

Past weeks render at `opacity: 0.55`. Week bars: `border-radius: 14px`, `height = score × 1.5px` (max 150px), with the band word above each bar (13px; `warn-text` for Crunch, `stone` for past weeks). Selected bar: `box-shadow: 0 0 0 3px #fff, 0 0 0 5px #0a1317`. Hover or click on a bar opens the week breakdown (exams, assignments, calendar events) plus one plain-language line, footed with "✓ Numbers checked against Canvas and your calendar" (12px `steel`, green check).

### 4.2 This-week bars (Home)
7 columns, `gap: 10px`, area height 170px, `height = hours / 6 × 140px`, `border-radius: 12px`, max width 36px. Today is `ink-deep`; other days are `rgba(0,100,224,0.22)`. The hour value (13px) sits above each bar and the day name below it. Today is labelled "Today".

### 4.3 Week grid (Plan, day by day)
- Columns: 52px time gutter + 7 days (`minmax(104px, 1fr)`), `gap: 6px`.
- Hours 8 am → midnight, **40px per hour** (640px tall). Even hours get a `rgba(10,19,23,0.08)` line, odd hours `0.04`. Gutter labels every 2 hours (12px `steel`).
- Today column: `background: rgba(255,255,255,0.45)`. Its header is an `ink-deep` pill with white text.
- Study block: `top = (start − 8) × 40 + 2`, `height = duration × 40 − 4`, `border-radius: 10px; background: #fff; border: 1px solid rgba(10,19,23,0.08); box-shadow: 0 1px 2px rgba(10,19,23,0.06); padding: 6px 8px 6px 11px;` 3px class-color bar on the left edge (inset 6px top/bottom). Title "ENGL · Essay 3 argument" 12px/700, time 12px `steel`. Hover/focus shows the Why tooltip below.
- Calendar event: `border: 1px dashed #b9c4d1; background-color: rgba(222,227,233,0.55); background-image: repeating-linear-gradient(135deg, rgba(93,108,123,0.10) 0 2px, transparent 2px 7px);` 12px `steel` text. Events never move.
- Text fits the block (QA1): the title is clamped to the lines that fit (15px each, at most 3) and short blocks drop the time line first (a 1 h block shows one title line, a 1.5 h block one title line and the time). The full name and time stay in the block's name, its tooltip and the drawer.
- Done block: whole block at `opacity: 0.6`, title line-through, time line "✓ Done · 10–12" (green `check` icon). Focus ring on blocks and busyness bars: `box-shadow: 0 0 0 2px #0a1317` (outline would be clipped by the column). Built as `components/WeekGrid.tsx`; the term chart (§4.1) as `components/BusynessChart.tsx`, default selected bar = the next Crunch week.
- Deadline chip above the day header: `background: #fde8ec; color: #b3112e; border-radius: 8px; padding: 4px 8px; font: 700 12px;` "Due 11:59 pm" / item name.
- Sessions (F14): the planner splits a long prep into sessions of up to two hours, so one item can fill a day with identically named blocks. When an item has two or more blocks in the week, each shows "· 1 of 3" after its time (12px `steel`, in the accessible name too). A week with deadlines but no study blocks still shows the grid and its deadline chips; the empty message is only for a week with neither. A past week says "This week is over." The "Not everything fits" line prints only the parts that exist ("Cut:", "Moved:").

### 4.4 Week at a glance (prep windows and overlap)
- Grid: 230px label column + 7 equal day columns, `gap: 16px`. Day columns have 1px `rgba(10,19,23,0.05)` vertical guides.
- One lane per assessment whose prep window touches the week. Lane height 52px. The label shows the class dot + assessment name (15px/600) and "On track · starts 5 days ahead, Sun Dec 6" (13px `steel`). In a what-if preview, a lane whose prep start moved adds " · was Tue Dec 1" and the line turns `ink-deep` 600, so the change shows even when both starts are before the week and the bar looks the same (added Dec 10).
- **Prep bar:** spans prep start → due day. `top/bottom: 6px; border-radius: 12px; background: {class color}1f` (12% alpha); `border: 1.5px solid {class color}80` (50% alpha); text "STAT 301 Midterm 2 prep" 13px/600 `ink-deep`. If it started before the week: begins at the left edge with "← since Sun" (12px `steel`). If it ends after the week: runs to the right edge with "due Tue Dec 15 →".
- **Due tile:** the due day cell, `top/bottom: 4px; border-radius: 12px;` solid class color, white text (`ink-deep` on ECON's amber), short name 13px/700 + time 12px at 85% opacity, `box-shadow: 0 4px 12px -6px {class color}`. The tile sits in its day column of a 7-column lane track and grows to fit its text (real Canvas names can be long, e.g. "Final Project Submissions to Gradescope due"): the name wraps, the time stays inside, and the lane row grows with it (min 52px). The prep bar stays 40px tall, centred in the row.
- **Calendar lane:** dashed event pills, same style as §4.3.
- **Overlap row:** one bar per day, `height = max(6, count × 9)px`, `border-radius: 10px`, max width 56px. Word above: "Calm" (0–2, `#b9c4d1`), "Busy" (3–4, `#5d6c7b`), "Overlap" (5+, `warn`, word in `warn-text`). "N at once" below.
- Confidence sets the lead time (display rule): Needs attention 6 days, On track 4, Strong 2; +1 for midterms, +3 for finals. Confidence chips above the grid let the student cycle a class through the three levels, and bars animate (`left/width 300ms`). A changed chip gets a 2px `ink-deep` border. "Reset" appears once anything changed.
- Headline pattern: "{Band} week: {n} things overlap on {Day}" or "{Band} week: prep is spread out".
- Built (F2), matching the mock-up: the prep bar runs from prep start to the **day before** the due tile (the due day belongs to the tile); the overlap count still includes the due day. "{n} things overlap" is used when the busiest day has 3 or more. The day guides are 1px `border-left` lines on a 7-column layer, not a gradient (the design guard allows no gradients there). The "Calm" word is `steel` (the pale `#b9c4d1` bar colour is too light for 12px text); the bar keeps `busy-normal`. The calendar lane uses the `.event` hatch from §4.3. Prep bars are links into Day by day (§3.37) with an accessible name like "STAT 301 Midterm 2 prep, Sun Dec 6 to Thu Dec 10. Show its study blocks in Day by day"; due tiles carry sr-only dates, the overlap row is a list with sr-only day names. Bars animate `left/width` and overlap bars `height` over 300ms; reduced motion turns both off. Built as `components/GlanceGrid.tsx`.

### 4.5 Confidence display
| Label | Range |
|---|---|
| Strong | above 0.85 |
| On track | 0.70–0.85 |
| Needs attention | below 0.70 |

Always show the word first (15–22px/600 `ink-deep`) and the number second (12–14px `steel`): "On track · confidence 0.82". The blend line under the slider reads exactly: "Runway thinks **0.75**. You said **0.85**. Planning uses **0.80**." (plan value = mean of the two).

### 4.6 Supporter busy strip
3 segments in a grid (`gap: 6px`), each an 8px tall pill bar in the band color with "This week · Normal" under it (12px). Crunch label in `warn-text`, 700.
- A prep bar one day wide (about 120px) reads "← since Fri prep" or "prep" with `padding: 0 8px; gap: 4px` (QA1): the full name is in the lane's left column and in the bar's name ("Since Fri prep, COMP SCI 400 Project P5, …").

## 5. Iconography
- Use the SVGs in `icons/` exactly (see `icons/README.md`). Do not swap in an icon library.
- Line icons only, `stroke="currentColor"`, `stroke-width: 1.5–2`, round caps and joins, 14–18px. No filled icons except dots and the logo.
- Icons used: bell, settings gear, sync arrows, check, close (×), send (up arrow), up/down/flat arrows (Why panel), document (source chip).
- No emoji anywhere. No illustrations of people. No stock photos.

## 6. Screens

All examples use the demo student below (§7). Screen order and names match `mockups/png` and `mockups/html`.

### Student
**01 Connect** (max 1120px). Setup nav capsule (logo + "Setting up for Maya Okafor"). Eyebrow "Step 3 of 3", page title "Connect Canvas", subline. Three step cards (glass, radius 20): Install ✓, Pair ✓ "Paired with canvas.wisc.edu", First sync (current step: a 2px `ink-deep` ring, drawn as `outline: 2px solid` on the glass card so the card keeps the glass shadow; see §3.29). Left card: live progress. The headline is "Reading your classes…", the progress bar is 8px with an `ink-deep` fill, and the log list (`aria-live="polite"`) shows "Found your courses · 5 courses", "Reading STAT 301 syllabus… · 3 of 5"; the current line has a hollow blue-ringed bullet. "Go to Home" is disabled until done. The mock-up's "Next: connect your calendar (optional)" line is left out: calendar connect (B6) was cut, so it would be dead text (QA M8). Before a device is paired the left card is the pairing card (§3.30). Right card: the trust box with ✓ "Reads your courses, grades and announcements" and × "Never sees your password", "Never submits, posts or messages anyone", "Never acts on instructions found inside course text", then "Remove anytime".

**02 Home.** Nav, then:
1. Header row: eyebrow "Monday, November 30 · Week 14 of 15", display "Good morning, Maya", subline "Two things are due this week. ENGL 201 is under its goal, so it gets the most study time.". On the right: `p-ink` "Start 10:00 study block" and `p-ghost` "Open plan".
2. Grid (`auto-fit, minmax(260px,1fr)`, gap 16): the question card spans 2 columns (attention badge "Needs your answer", 22px question, 15px explanation, Yes / No / See announcement), then the stats card ("Planned this week" 31.5 h figure-md, then 94% on time and 1.2 days early as figure-sm pairs).
3. "Classes" heading + "See all" link, then 5 glass class cards (`minmax(210px,1fr)`, gap 16). Each card: code 15px/700 + short name 13px `steel`, class dot right; grade letter figure-lg + percent 16px `charcoal`; progress bar with goal tick and caption; bottom row with a status badge and "Midterm 2 · Dec 11" (13px `steel`).
4. Two cards (`minmax(420px,1fr)`): **Coming up** (date tile rows: title 16px/600, "ECON 101 · 11:59 pm" meta, status badge right; moved items say "was Wed Dec 9" and use the Date changed badge) and **This week** (§4.2 bars, then "Planned around" and "Coming weeks" key/value lines).
5. **What Runway changed** feature card, split 1.5fr / 1fr. Left: "Plan updated" success badge + meta, card-title-lg, explanation, quote block, Undo / Revert. Right: caption "Also today" + small linked well rows with a dot (held announcement = `warn` dot, waiting question = attention dot).

**03 Class page** (STAT 301). Breadcrumb "Classes / STAT 301". Hero glass card (padding 32), split 1.4fr / 1fr:
- Left: class dot + "STAT 301 · Prof. Dana Lee"; page-title class name; "On track" (22px/600) + "confidence 0.75, down from 0.82 after Quiz 3"; "You need **95.9%** on the final for an AB, or **79.3%** to keep your B." (17px).
- Right: well with the grade figure-xl "B" + "83.1%", the 8px progress bar, then Next and Final rows.

Then 1.4fr / 1fr:
- **Why Runway says "On track"**: rows with a 28px circular arrow chip (up `success-text`, down `charcoal`, flat `steel`), the sentence (15px), and a source link right (13px/700). Example rows: "Quiz 3: 12.5/20 (62.5%), below your target" → Canvas · Quiz 3 grade, and "Well above the class mean of 40.5% on Quiz 3, so the drop counts less". Footer note in `rgba(0,100,224,0.07)`: the class-standing explanation. The subheading under the title reads "Each line links to where it came from. An up arrow raises the confidence score, a down arrow lowers it." (`meta`), because an arrow is the row's effect on the score, not whether the news is good: a grade under target can still raise it.
- Right column: **What to study** (wells: topic 16px/600, instructor quote, "In your plan: Mon Dec 7, 10 am · 1.5 h focus block") and **Coming up** with source text ("From syllabus, page 3").

Bottom: the confidence card ("How sure do you feel about STAT 301?", the slider labelled Not sure ↔ Very sure, and the blend sentence).

**04 Plan (day by day).** Eyebrow "Plan v15 · updated today 9:12 am", title "This week", subline "31.5 h of study, Nov 30 – Dec 6. Normal week." Right: segmented Week/Term + `p-ghost` "Plan history". The "Not everything fits" banner (warn dot, what was cut and why, what moved and why, `.sm` "See free time"). Then the week grid (§4.3) and the Plan history drawer (300px glass aside): version rows (15px/700 version, date right, reason 14px). The current version has a well background and "Current plan" in `success-text`; older versions have `.sm` "Restore vN".

**04b Week at a glance.** Same header pattern with segmented "Day by day / At a glance" and the week arrows (§3.59; the mock-up drew week pills "Nov 30 · Dec 7 · Dec 14"). Then the confidence chip bar, the glance grid (§4.4), and the footnote "Bars are prep windows, not hours. Solid tiles are due dates."

**05 Notifications** (max 1040). Title + segmented tablist "Needs you {count badge}" / "Updates 3". Needs you: change cards (§3.21). Updates: one glass card of rows (title 17px/600, explanation 15px, `.sm` action, timestamp right). Footer line: "Missed blocks never pile up here. Runway quietly moves or drops them and notes it in your plan."

**06 Study Buddy.** Built narrow on Dec 9 (corrections only, INTERACTIONS 06): the subtitle reads "Tell Runway when something it read from Canvas is wrong, when you have finished something, or when you want study blocks added or removed. Not shared with instructors or your school."; the starter chips are Cancelled, Only a placeholder, Moved, Done, Remove study blocks, Add study time; the nav capsule stays full width and only the conversation column is 860px; the proposal well is a list (`rgba(255,255,255,.6)`, 1px hairline border, radius 16, padding 14px 18px) of item (15px/600 `ink-deep`) and change (14px `steel`, `.num`); the composer placeholder is "For example: LIS Exam 2 was cancelled, or add 2 hours for STAT 301 on Dec 10". A proposal that removes or adds study blocks lists the day and time of each block in the change column. The full design below is the later build. Title + "An AI study helper that answers from your own classes. Not shared with instructors or your school." Conversation column 860px:
- User bubble: right-aligned, `ink-deep` background, white 16px text, `border-radius: 22px 22px 6px 22px`, padding 12px 18px, max 75%.
- Buddy bubble: glass, `border-radius: 22px 22px 22px 6px`, padding 20px 22px, max 88%, with source chips.
- Plan change: a before/after well ("Now 31.5 h → Lighter 24 h", the list of moves with dots) and `p-ink` Apply / `p-ghost` Cancel. After Apply: a check circle + "Done. This week is now 24 h. Saved as plan v16." + Undo. Collapsed `<details>`: "3 tool calls · every number checked" (12px mono steps).
- Suggestion chips (`.sm p-ghost`): "What do I need on the final?", "What does Midterm 2 cover?", "I'm swamped this week". Then the composer.
- No mood, stress or wellness features.

**07 Settings · Sharing.** 220px settings sub-nav (tabs, left-aligned: Connections, Autonomy, Sharing, Privacy and data) + content.
- **Share with a supporter**: relationship radio pills (Parent / Advisor / Tutor; selected = `ink-deep` fill), email input, scope toggles (Status on by default, Schedule, Grades off by default with the warning "Grades can feel like pressure. Only turn this on if you want to." in `warn-text`), the line "Never shareable: Study Buddy chats, instructor feedback, emails.", then one `p-ink` "Create code". The email input is optional ("Their email (optional)"). After Create, a `.well` (padding 16px 18px, gap 10) holds the caption "Code for your parent" (14px/700 `steel`), the code (26px/700 `ink-deep`, `.num`), one 15px `charcoal` line on where to enter it and until when, and `.sm p-ghost` Copy code / Copy link (Dec 10; there was Send invite / Copy invite link, but no email was ever sent).
- **People who can see your summary**: rows with a 44px avatar, "Mom · Parent", "Sees status and schedule · Last viewed Tue 8:14 PM", Revoke. Below it the caption "VIEW LOG" and entries like "Mom viewed your summary · Tue 8:14 PM".
- **What Runway stores**: a 3-column table (SOURCE / STORED / NEVER, 12px/700 header) by source, the provider line, Download my data, and destructive Delete everything….
- **Built (F7)** in `screens/Settings.tsx` + `components/settings/`. Departures from the mock-up, on purpose: Schedule is off by default (the mock-up drew it on; INTERACTIONS and least-sharing say only Status is on); the email field starts empty (the mock-up shows a filled example); no Gmail row in What Runway stores and no Gmail connector anywhere (Runway has no email connector, F10); the provider line says only "AI provider: Gemini on Vertex AI." (the mock-up's provider name and its training claim were not ours to promise); times are lowercase ("Tue 8:14 pm", §8). The other three sections (Connections, Autonomy, Privacy and data) are not drawn; they reuse the glass card, §3.39–3.45 and the What Runway stores card.

### Supporter
**08a Roster.** Supporter nav. Title "Students who share with you". Glass student cards (`minmax(320px,1fr)`): name 18px/600, year and major, updated time; neutral count badges ("4 On track", "1 Needs attention"); a 3-week busy strip; footer "Shares: status, schedule. Not shared: grades."

**08b Summary** (max 1120). Eyebrow "Shared by Maya · updated today 9:12 am", title "How Maya's term is going". A glass capsule on the right: "Maya shares: **status, schedule**. Not shared: **grades**."
- **How you can help** feature card: caption, headline "Finals week, Dec 14–18, is her busiest stretch", a paragraph with inline data chips, 3 bullet suggestions, and "Written by Runway from what Maya shares…" (12px).
- Classes card (label words only, never grades).
- Busy weeks card with the strip and a "Leave Maya a note" textarea + Send note.
- Footer: "You can't change Maya's plan or settings. Maya sees when you open this page."
- **Built (F8)** in `screens/Supporter.tsx`, `screens/SupporterSummary.tsx` and `components/supporter/` (routes `/supporter`, `/supporter/students/{id}`, supporter role only). Departures, on purpose: the demo supporter is Kelly Brooks on both pages (the 08b mock-up shows Maya's mom in the nav); the nav has Sign out (§3.46); a `p-link` "All students" sits above the summary; the roster footer names everything not shared ("Not shared: schedule, grades." for a student who shares only status; the mock-up dropped schedule). A class row shows a grade ("On track · 84.6%") only when the API sends one, which it does only when the student shares grades. When the AI brief is unavailable the card says "What Maya shares" and one plain line.

### Admin
**09 Admin.** Admin nav (tabs Runs / Held / Usage / Evals; an "Example numbers" attention badge while data is fake).
- 4 stat cards (caption, figure 30px, meta).
- **Recent runs**: a table with columns RUN (mono 13px), STUDENT (hashed id, mono `steel`), TRIGGER, RESULT (`warn-text` 600 if anything was held), TIME, AT. Rows are buttons with `aria-expanded`. Expanded rows show a numbered mono trace inside a well; refused steps start with "REFUSED" in `warn-text` 700.
- **Held for review**: rows "Held because: …" with Release / Discard.
- **Latest evaluation**: name, score (700, right), n (`steel`).
- **Built (F9)** in `screens/Admin.tsx` and `components/admin/` (admin role only). Runs is the mock-up; Held lists every held item; Usage shows the stat cards and tokens by day (§3.50); Evals shows every group and the cases that failed. Departures, on purpose: no email connector (F10), so the mock-up's "Gmail: instructor email" run and "ENGL 201 email" held item are a Canvas announcement posted by someone who isn't the instructor; the evaluation card shows the **real** run from `eval/results.json` (75 cases, Dec 5, 74 passed) grouped by case tags, with "Real run on {model}…" under it, instead of the mock-up's example numbers; Discard asks first (it can't be undone) while Release applies at once; Sign out sits in the nav; the newest run is open on load, as drawn.

## 7. Demo data (use exactly; numbers must agree across screens)
- Student: Maya Okafor, junior, Statistics. Today: **Mon Nov 30, 2026**, week 14 of 15. Finals Dec 14–18. UW scale: A 93, AB 88, B 83, BC 78, C 70.
- Classes:

| Class | Grade | Goal | Confidence | Next |
|---|---|---|---|---|
| STAT 301 | B 84.6% | AB 88% | 0.82 On track | Midterm 2, Fri Dec 11, 11 am (moved from Wed Dec 9) |
| ENGL 201 | BC 82.1% | AB 88% | 0.68 Needs attention | Essay 3, Fri Dec 4, 11:59 pm |
| MATH 340 | A 95.2% | A 93% | 0.93 Strong | Midterm 2, Thu Dec 10, 7:15 pm |
| COMP SCI 400 | AB 90.3% | A 93% | 0.83 On track | Project P5, Tue Dec 8, 10 pm |
| ECON 101 | B 86.0% | AB 88% | 0.79 On track | Quiz 8, Thu Dec 3, 11:59 pm |

- Finals: MATH Tue Dec 15, STAT Wed Dec 16, ECON Thu Dec 17, ENGL portfolio Fri Dec 18.
- Busyness: Nov 16 46 Normal · Nov 23 22 Light · Nov 30 59 Normal · Dec 7 65 Heavy (2 exams + P5) · Dec 14 100 Crunch (4 finals).
- This week: 31.5 h. Daily hours: Mon 5, Tue 3.5, Wed 3, Thu 4.5, Fri 6, Sat 3.5, Sun 6. By class: COMP SCI 9.5, ENGL 7.5, STAT 6, MATH 4.5, ECON 4. 94% on time; 1.2 days early on average.
- Calendar: shift at Union South Tue/Thu 5–9 pm; career fair Wed Dec 2 1–5 pm; birthday dinner Sat Dec 5 6–9 pm.
- After Quiz 3 posts: 12.5/20 (62.5%), class mean 40.5%; STAT shows 83.1% in Canvas, counts as 84.5% for confidence; confidence 0.82 → 0.75. Final needed: 95.9% for AB, 79.3% for B.
- Announcement quote: "Midterm 2 is moving from Wednesday Dec 9 to Friday, December 11, same time (11:00 am)." Plan v14 → v15.
- Unsure item: ECON Quiz 8 maybe moving to Thu Dec 10, Runway 48% sure.

## 8. Copy rules
- Sentence case everywhere. Title case is only for proper nouns and course codes.
- Status vocabulary (exact): **Studying, Not started, Date changed, Done, Needs your answer, Plan updated, Held for review**; class labels **Strong, On track, Needs attention**; bands **Light, Normal, Heavy, Crunch**; overlap **Calm, Busy, Overlap**.
- Times: "11:59 pm", "10 am", "2–3:30 pm" (en dash, lowercase am/pm). Dates: "Fri Dec 11", "Dec 14–18".
- Hours: "31.5 h". Confidence: two decimals ("0.75"). Percent: one decimal for grades ("84.6%").
- Metrics first, short sentences: "You need 95.9% on the final for an AB."
- Every AI-written line that contains numbers carries a check line ("Numbers checked against Canvas and your calendar" / "every number checked").
- Never cute about stress. Never guilt ("You missed…"). Use quiet notes ("Moved … to …").

## 9. Accessibility
- Text contrast meets WCAG AA. `steel` (#5d6c7b) is the lightest color allowed for text smaller than 18px. `stone` (#8595a4) is only for struck-through or past items next to a stronger label.
- Status is never color alone: every color is paired with a word.
- Touch targets ≥ 44px (the 36px `.sm` buttons are allowed only inside rows on desktop; use 44px on mobile).
- Real elements: `<button>`, `<a href>`, `<input>` + `<label>`, `role="tablist"/"tab"`, `role="switch"`, `aria-pressed`, `aria-expanded`, `aria-current`. Icon-only buttons have `aria-label`. Live progress uses `aria-live="polite"`. Charts carry an `aria-label` that reads the full data.
- Inputs are 16px so iOS does not zoom.
- Respect `prefers-reduced-motion`.
- Each page sets its own title, "{page} · Runway" (`lib/usePageTitle.ts`), and a visually hidden `aria-live="polite"` region (`components/RouteAnnouncer.tsx`) reads the new title after each in-app navigation.
- White text sits only on class colours where it reaches 4.5:1 (STAT, ENGL, COMP SCI). On the yellow ECON and green MATH tiles text is `ink-deep`.
- Every tab's `aria-controls` must point at a panel that exists, in loading and error states too (render the panels and put the skeleton or error inside them).
- An `aria-label` on a control with visible text contains that text, word for word and in order, ideally first ("ENGL · Essay 3 argument, 10–12, Mon Nov 30. Open block"), so voice-control users can say what they see (WCAG 2.5.3). Put a real space (`{' '}`) between sibling spans so their words don't run together. Text in parentheses doesn't count toward the match.
- `tests/a11y.spec.ts` runs axe-core (`@axe-core/playwright`, WCAG 2.0–2.2 A and AA plus best practice) on every screen and state and expects no violations. With `tests/a11y-audit.ts` it also checks every screen and its dialogs, drawers, loading and error states for names, labels, headings, landmarks, duplicate ids, SVGs, target size (24px minimum) and contrast, plus console errors, page titles and a focus ring on every Tab stop. Add new screens and states to it.

## 10. Do and don't
**Do**
- Use `.glass` for every card, the nav and segmented controls, over the backdrop washes.
- Keep exactly one `p-ink` button per card.
- Put the word before the number.
- Link every derived number to its source.
- Use class colors only for small identity marks (dots, the left edge of blocks, prep bars, due tiles).

**Don't**
- No gradients other than the three page washes. No colored or glowing shadows (except the due-tile class shadow). No 3D bevels or keycap buttons.
- No dark sidebar or left nav; navigation is the floating capsule.
- No serif or monospace display type. Mono is only for admin traces and run ids.
- No uppercase tracked micro-labels except the few captions defined here ("HOW BUSY YOUR TERM LOOKS", "VIEW LOG", "HOW YOU CAN HELP").
- No red for anything that doesn't need action. No overdue lists.
- No grades in the supporter view unless the student turned Grades on. Show label words only.
- No emoji, mascots, stock photos or illustrations of people.

## 11. Ready-to-use CSS

```css
:root {
  --backdrop:#eef2f6; --ink-deep:#0a1317; --ink:#1c1e21; --charcoal:#444950; --steel:#5d6c7b; --stone:#8595a4;
  --hairline:#ced0d4; --hairline-soft:#dee3e9; --divider:rgba(10,19,23,.07);
  --primary:#0064e0; --primary-deep:#0457cb; --focus:#1876f2;
  --warn:#e41e3f; --warn-text:#b3112e; --warn-tint:#fde8ec;
  --info-tint:#e6f0fc; --attention:#f2a918; --attention-tint:#fdf1d6; --attention-text:#7a4f00;
  --success:#31a24c; --success-tint:#e7f5ea; --success-text:#1e6b31;
  --busy-light:#dee3e9; --busy-normal:#b9c4d1; --busy-heavy:#5d6c7b; --busy-crunch:#e41e3f;
  --class-stat:#0064e0; --class-engl:#a121ce; --class-math:#31a24c; --class-cs:#5d6c7b; --class-econ:#f2a918;
  --font:-apple-system,BlinkMacSystemFont,'SF Pro Text','Segoe UI',Roboto,Helvetica,Arial,sans-serif;
  --mono:ui-monospace,SFMono-Regular,Menlo,monospace;
}
body{margin:0;font:16px/1.5 var(--font);letter-spacing:-.16px;color:var(--ink);-webkit-font-smoothing:antialiased}
.app{min-height:100vh;background-color:var(--backdrop);background-image:radial-gradient(55% 45% at 8% 0%,#dce6f4 0%,rgba(238,242,246,0) 70%),radial-gradient(45% 40% at 96% 12%,#e2eee8 0%,rgba(238,242,246,0) 70%),radial-gradient(55% 45% at 70% 100%,#e8e5f2 0%,rgba(238,242,246,0) 70%)}
.num{font-variant-numeric:tabular-nums}
a{color:var(--primary);text-decoration:none} a:hover{color:var(--primary-deep)}
.glass{background:rgba(255,255,255,.64);-webkit-backdrop-filter:blur(28px) saturate(170%);backdrop-filter:blur(28px) saturate(170%);border:1px solid rgba(255,255,255,.75);box-shadow:inset 0 1px 0 rgba(255,255,255,.95),0 0 0 1px rgba(10,19,23,.05),0 12px 32px -14px rgba(10,19,23,.14);border-radius:24px}
@supports not ((backdrop-filter:blur(1px)) or (-webkit-backdrop-filter:blur(1px))){.glass{background:rgba(255,255,255,.92)}}
.well{background:rgba(255,255,255,.7);border:1px solid rgba(10,19,23,.06);border-radius:16px}
.pill{box-sizing:border-box;min-height:44px;padding:0 22px;border-radius:100px;font:700 14px var(--font);letter-spacing:-.14px;display:inline-flex;align-items:center;justify-content:center;gap:8px;cursor:pointer;white-space:nowrap;text-decoration:none;transition:transform 120ms ease,background-color 160ms ease,border-color 160ms ease}
.pill:active{transform:scale(.97)}
.pill.sm{min-height:36px;padding:0 16px;font-size:13px}
.p-ink{background:var(--ink-deep);color:#fff;border:2px solid var(--ink-deep)} .p-ink:active{background:var(--charcoal);border-color:var(--charcoal)}
.p-ghost{background:rgba(255,255,255,.55);color:var(--ink-deep);border:2px solid rgba(10,19,23,.12)} .p-ghost:hover{border-color:rgba(10,19,23,.26)}
.p-link{background:transparent;color:var(--primary);border:2px solid transparent;padding:0 12px}
.p-dis{background:var(--hairline-soft);color:var(--steel);border:2px solid var(--hairline-soft);cursor:default}
.tab{display:inline-flex;align-items:center;gap:8px;height:40px;padding:0 16px;border-radius:100px;font:700 14px var(--font);letter-spacing:-.14px;color:var(--ink);transition:background-color 160ms ease}
.tab:hover{background:rgba(10,19,23,.05)} .tab[aria-current="page"],.tab[aria-selected="true"]{background:var(--ink-deep);color:#fff}
.iconbtn{position:relative;width:44px;height:44px;border-radius:50%;display:inline-flex;align-items:center;justify-content:center;background:rgba(255,255,255,.6);border:1px solid rgba(10,19,23,.08);color:var(--ink);transition:transform 120ms ease}
.iconbtn:active{transform:scale(.94)}
.badge{display:inline-flex;align-items:center;gap:6px;height:26px;padding:0 11px;border-radius:100px;font:700 12px var(--font);white-space:nowrap}
.row{border-radius:16px;transition:background-color 140ms ease} .row:hover{background:rgba(255,255,255,.65)}
.chk{width:24px;height:24px;border-radius:50%;border:2px solid #b8c0c9;background:#fff;display:inline-flex;align-items:center;justify-content:center;padding:0;cursor:pointer;transition:background-color 140ms,border-color 140ms,transform 120ms}
.chk[aria-pressed="true"]{background:var(--ink-deep);border-color:var(--ink-deep)} .chk:active{transform:scale(.9)}
.tog{width:44px;height:26px;border-radius:100px;border:0;padding:3px;background:var(--hairline);display:inline-flex;cursor:pointer;transition:background-color 160ms}
.tog[aria-checked="true"]{background:var(--ink-deep)}
.tog .knob{width:20px;height:20px;border-radius:50%;background:#fff;box-shadow:0 1px 3px rgba(10,19,23,.25);transition:transform 160ms}
.tog[aria-checked="true"] .knob{transform:translateX(18px)}
:is(.pill,.tab,.iconbtn,.chk,.tog):focus-visible{outline:2px solid var(--focus);outline-offset:3px}
@media (prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important}}
```

## 12. Known gaps
- **Dark mode:** no tokens yet. If added, keep the same layouts and swap the backdrop to a near-black with a low-opacity dark glass. Do not reuse light-mode alphas.
- **Mobile:** no mock-ups yet. Collapse grids to one column under 768px, turn the nav capsule into a bottom tab bar (Home, Plan, Classes, Study Buddy (labelled "Buddy" there, accessible name still "Study Buddy"), bell, avatar), keep 44px targets, and pin the chat composer above the keyboard. **Built for the student pages (QA1):** in `base.css` under `@media (max-width:767px)`: `.nav-main` is fixed 12px from the bottom and sides (wordmark and sync label hidden, tabs 44px tall), `.page` padding `12px 16px 104px`, `.stack-sm` grids become one column, `.plan-body` stacks Past changes under the grid, and the week grid scrolls sideways inside its card. The supporter and admin shells are not adapted yet.
- **Lead-time rule (§4.4):** the 6/4/2-day rule is a display placeholder. The real planner supplies start dates and the UI only draws them.

## 13. Recommended stack and build order

This is the stack that will reproduce the mock-ups most faithfully. Use it unless the repo already has a different stack, in which case keep these rules and port the tokens.

- **Next.js (App Router) + React + TypeScript.**
- **Tailwind CSS v4**, with `tokens/tailwind-theme.css` imported after `@import "tailwindcss";`. It provides the colors, type sizes, radii, shadows and the `glass` / `app-backdrop` utilities. Or use the plain `tokens/tokens.css` classes; don't mix in other design tokens.
- **Radix UI primitives (unstyled)** for behavior and accessibility only: Tabs, Switch, Tooltip, Dialog, Slider, Collapsible, RadioGroup. Style them with the tokens. Do **not** install a styled kit (MUI, Chakra, a default shadcn theme, Bootstrap); they bring their own look.
- **Charts are hand-built** with divs and CSS (busyness bars, week grid, prep lanes, overlap bars). No chart library is needed, and one would fight the design.
- **Icons** as React components generated from `icons/*.svg` (copy the paths; keep `currentColor`).
- **Font:** the system stack only. Do not load Inter, Geist or any web font. On non-Apple systems the stack falls back to Segoe UI / Roboto by design.
- **Motion:** CSS transitions with the timings in `motion`. No animation library needed.
- **Visual check:** Playwright screenshots at 1440×900 viewport, `fullPage: true`, compared side by side with `mockups/png`.

Build order (each step reusable by the next):
1. Tokens + base styles (`app-backdrop`, `glass`, type classes) and the page shell (§2).
2. Primitives: Button (`ink`, `ghost`, `link`, `disabled`, size `sm`), Tab, SegmentedControl, IconButton, Badge (5 tones), Dot, Row, Well, Checkbox, Toggle, Input/Textarea, QuoteBlock, SourceChip, Tooltip, Modal.
3. Composites: NavCapsule (student, supporter, admin variants), ClassCard, GradeBar, DateTile, ComingUpRow, NeedsYouItem, ChangeCard (default, undone, reverted, unsure), WeekBars, BusynessChart, WeekGrid, GlanceGrid, StatCard, RunRow.
4. Screens in this order: 02 Home, 04 Plan, 04b Week at a glance, 05 Notifications, 03 Class page, 06 Study Buddy, 01 Connect, 07 Settings, 08a/08b Supporter, 09 Admin.
5. Wire to `data/demo-data.json` first; swap in real APIs later without touching the components.
