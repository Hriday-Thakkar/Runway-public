# Runway: UI instructions for Claude Code

Paste this into the repo's `CLAUDE.md`, or keep it as `design/CLAUDE.md` and reference it from the root `CLAUDE.md`. These rules apply to every task that touches UI.

## Before any UI work
1. Read `design/DESIGN.md` in full. It is the source of truth for colors, type, spacing, radii, glass, components, copy and accessibility.
2. Open the matching mock-up for the screen you're building:
   - Pixel reference: `design/mockups/png/{student|supporter|admin}/<screen>.png`
   - Exact markup and CSS: `design/mockups/html/{student|supporter|admin}/<screen>.html`
3. Read that screen's section in `design/INTERACTIONS.md` for behavior, and the empty, loading and error states.
4. Use `design/data/demo-data.json` for demo content. Numbers must match across screens.

## Hard rules
- Use only the tokens in `design/tokens/` (`tailwind-theme.css` or `tokens.css`). No new hex values, font sizes, radii, shadows or gradients. If something is missing, extend the closest pattern and add it to DESIGN.md in the same change.
- Font: the system stack in DESIGN.md. Never add Inter, Geist, Instrument Serif or any web font.
- Icons: only the SVGs in `design/icons/`. No icon libraries, no emoji.
- Every button is a pill. Exactly one primary (`ink`) button per card.
- Cards, the nav capsule and segmented controls are glass over the page backdrop. Nothing else gets a shadow.
- Red (`warn` #e41e3f) only for things that need action: Needs-you items, Crunch weeks, overlap peaks, deadlines in the week grid, moved exams, destructive actions.
- Words before numbers ("On track · 0.82"). Plain status words only (see DESIGN.md §8). No overdue lists.
- Accessibility: real buttons, links and labels; `aria-*` as in DESIGN.md §9; 44px targets; visible focus ring; respect reduced motion.
- Don't use the mock-up HTML as production code. Rebuild it as components (DESIGN.md §13), but match it visually.

## Stack
(Project decision: Vite instead of Next.js, to match the proposal and the course stack. Everything else below is unchanged.)

Vite, React, TypeScript, React Router, Tailwind CSS v4 with `design/tokens/tailwind-theme.css`, and Radix UI primitives (unstyled) for Tabs, Switch, Tooltip, Dialog, Slider, Collapsible and RadioGroup. Hand-build the charts with divs and CSS. No styled component kits.

## Definition of done for a screen
- Playwright screenshot at 1440×900, full page, matches the PNG in layout, spacing, color and type. Small text-rendering differences are fine; layout drift is not.
- All interactions and states from INTERACTIONS.md work, including keyboard use.
- No console errors. Lighthouse accessibility score ≥ 95.
