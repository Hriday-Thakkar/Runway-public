# Runway design kit

Everything Claude Code needs to build Runway's UI to match the approved mock-ups.

## How to use
1. Unzip into your repo as a `design/` folder (so paths look like `design/DESIGN.md`).
2. Copy the contents of `design/CLAUDE.md` into your repo's root `CLAUDE.md`, or add the line: `For any UI work, follow design/CLAUDE.md.`
3. Ask Claude Code to build screens in the order in `DESIGN.md` §13, one at a time, for example: "Build the 02 Home screen per design/CLAUDE.md, using design/data/demo-data.json."

## What's inside
| Path | What it is |
|---|---|
| `CLAUDE.md` | Rules and workflow for Claude Code |
| `DESIGN.md` | The design system: tokens, components, charts, screens, copy, accessibility, stack |
| `INTERACTIONS.md` | Behavior per screen, plus empty, loading and error states |
| `tokens/tokens.css` | Plain CSS variables and base component classes |
| `tokens/tailwind-theme.css` | Tailwind CSS v4 `@theme` plus `glass` and `app-backdrop` utilities |
| `icons/*.svg` | Every icon used, with `icons/README.md` |
| `data/demo-data.json` | Demo student, classes, plan, notifications, supporter and admin data |
| `mockups/png/{student,supporter,admin}/` | Full-page 2× screenshots at 1440px wide |
| `mockups/html/{student,supporter,admin}/` | Static HTML and CSS for each screen (open in a browser) |

## Screens
- **Student:** 01 Connect, 02 Home, 03 Class page (STAT 301), 04 Plan, 04b Week at a glance, 05 Notifications, 06 Study Buddy, 07 Settings · Sharing
- **Supporter:** 08a Roster, 08b Student summary
- **Admin:** 09 Admin

## Notes
- The PNGs were rendered on Linux with Inter standing in for Apple's system font. The HTML files show the real font on a Mac.
- HTML snapshots are reference only (static, no scripts). Interactions are described in `INTERACTIONS.md`.
- Admin numbers and the 6/4/2-day lead rule on Week at a glance are placeholders.
