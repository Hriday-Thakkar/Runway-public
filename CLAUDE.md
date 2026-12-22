# CLAUDE.md

Runway: reads a student's Canvas data, uses AI to plan study time, and re-plans when something changes (see `docs/proposal.md`, the plan of record). Course project for CS 639; final submission Dec 8, 2026.

For any UI work, follow `design/CLAUDE.md` (design system, mock-ups, interactions, demo data). The frontend stack is **Vite + React + TypeScript + Tailwind v4 + Radix primitives**, not the Next.js named in the kit; every other rule in the kit still applies.

## Frontend (`frontend/`)
- `npm run dev` (http://localhost:5173), `npx tsc --noEmit -p tsconfig.app.json`, `npm run build`, `npm test` (unit tests + design guard), `npx oxlint`, `npx playwright test` (screenshots land in `frontend/tests/shots/`, compare them with `design/mockups/png/`).
- Screens read data only through `src/data/` (`useRunway`). It serves `design/data/demo-data.json` today; swap in the real API there, not in components.
- Charts are hand-built with divs and CSS. No chart library, no styled component kit, no web font, no icon library.

## UI hard rules (full list in `frontend/CLAUDE.md` and `design/CLAUDE.md`)
- Before any UI work read `frontend/CLAUDE.md`, `design/DESIGN.md`, the screen's mock-up PNG/HTML and its `design/INTERACTIONS.md` section.
- Tokens only: no new hex, size, radius, shadow or gradient. System font only (`var(--font)`); no web fonts.
- Icons only from `design/icons/` (`<Icon name>`); no icon library, no emoji, no photos.
- Every button is a pill; exactly one primary (`ink`) button per card.
- Glass only on cards, the nav capsule and segmented controls. No other shadows.
- Red (`warn`) only for things that need action. No overdue lists, no guilt copy.
- Words before numbers ("On track · 0.82"); status words exactly as in DESIGN.md section 8.
- 44px targets, visible focus ring, `aria-label` on icon-only buttons, respect reduced motion.
- No chart library, no styled UI kit, no animation library; charts are divs and CSS.
- Screens read data only through `frontend/src/data/`; never import the demo JSON in a screen.
- If the design does not cover something, extend the closest pattern and add it to `design/DESIGN.md` in the same change.
- `npm test` in `frontend/` enforces the colour, font, shadow, gradient, emoji, package and a11y rules; fix violations, never widen its allowlist.

## Rules
- No secrets in the repo. Do not weaken CI (`allow_failure`, `|| true`).
