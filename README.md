# Runway

Runway reads a student's Canvas courses and works out **when they should start preparing** for each exam and deadline. When something changes in Canvas ("the midterm moves to Friday"), an AI agent re-plans, shows the student exactly what it changed and why, and lets them **undo it with one click**.

CS 639 final project, team 39.

Live app: **https://34-9-105-205.sslip.io** (health check: https://34-9-105-205.sslip.io/health)

> This is a clean copy of the team's course project, without its commit history. The CI and deployment described below ran on GitLab; that configuration and some internal course documents are not included here.

## Team

| Name | Area |
|---|---|
| Ankit Modi | Platform: database, sign-in and roles, CI, deployment |
| Arnav Batra | Canvas data: Chrome extension, ingest, change detection |
| Hriday Thakkar | AI: announcement reader, verifier, planning agent, confidence score, evaluation |
| Sehar Randhawa | Frontend: student, supporter and admin screens |

## What it does, and for whom

**For an undergraduate taking 4 to 6 courses on Canvas.** Canvas shows what is due, not when to start. Dates change in announcements that are easy to miss, and every class gets the same last-minute treatment. Runway:

- **Connects read-only.** A Chrome extension reads the student's own Canvas through their logged-in session (GET requests only) and sends classes, assignments, grades and announcements to Runway. It never sends cookies or passwords and never writes to Canvas.
- **Reads announcements.** The model proposes what a post changed; plain code then checks the quote really appears in the text, recomputes the date, matches exactly one assessment and looks for text that is talking to the AI. The result is one of four decisions: act, ask the student, hold for review, or ignore.
- **Reads the syllabus.** The model reads each class's syllabus (from the Canvas Syllabus tab, a PDF or Word file the extension downloads, or text the student pastes in) for its own letter-grade boundaries, weights and dates, and code checks that every fact quotes the syllabus word for word. The student also sets the grade they aim for in each class.
- **Scores confidence per class.** A confidence score (nine signals, all weights in one versioned file, snapshots never edited) says how ready the student is for each class. Low confidence means earlier start dates and more study time.
- **Plans and re-plans.** A planner builds day-by-day study blocks. When a fact changes, a planning agent simulates up to three plans and commits one, with a short explanation that holds no numbers (every date and count comes from code). If the model is down, plain code makes the plan and the card says so.
- **Keeps the student in control.** Every change is a decision card with the quote, the effect and **Undo**. When Runway is unsure it asks instead of acting. Undo saves a new plan version that is an exact copy of the old one, so no version is ever edited.
- **Warns about crunch weeks.** Week at a glance shows prep windows and the days where too much overlaps, with a what-if preview.
- **Shares with a supporter.** A parent, advisor or tutor sees only the scopes the student chose, and the student sees a log of when they looked.

A second role, the **supporter**, and a third, the **admin** (run traces, held extractions, evaluation results), use the same app.

### Screens

Sign in and connect, Home, Class page (grade trend and a "Why" panel), Plan, Week at a glance, Notifications (decision cards), Settings and sharing (including export and delete your data), Supporter roster and summary, Admin console. Study Buddy (chat) was designed and **cut**; see "What is not built".

## How to run it

### Live

Use the URL above. During the course, every push to the GitLab `main` branch deployed it (see [deploy/README.md](deploy/README.md)).

### Locally with Docker

With Docker running, from the repository root:

```bash
docker compose up --build
```

- Web app: http://localhost:5173
- API: http://localhost:8000/health and the interactive API page at http://localhost:8000/docs

The `api` service creates or updates the database tables each time it starts. No credentials are needed: the model is mocked (`MODEL_PROVIDER=mock`). Ports 5173 and 8000 must be free. Use `--build` again after pulling or changing code. Stop with Ctrl+C; `docker compose down` removes the containers and `docker compose down -v` also erases the local database.

**Load the demo student (Maya)** once `api` is up. Choose a password of at least 8 characters; it is read from your shell and never stored in the repository:

```bash
printf 'Demo password: '; read -rs SEED_STUDENT_PASSWORD; echo; export SEED_STUDENT_PASSWORD
docker compose exec -e SEED_STUDENT_PASSWORD api python scripts/seed_demo.py
```

Maya's address is `maya@example.com`. Running it again changes nothing; add `--reset` to load the demo data afresh. Set `SEED_SUPPORTER_PASSWORD` or `SEED_ADMIN_PASSWORD` (and pass each with `-e`) to also create `supporter@example.com` or `admin@example.com`. Sign in at http://localhost:5173.

The database password in `docker-compose.yml` is a placeholder for this local stack only. MySQL is not reachable from outside Docker, and deployment takes its real secrets from the server's `.env`, which is never committed.

### The Chrome extension

To sync a real Canvas, build and load the extension and pair it with a code from the Connect screen. Steps: [extension/README.md](extension/README.md). The extension only talks to Canvas with GET requests; a unit test fails on anything else.

### Tests and checks

| What | Command |
|---|---|
| Backend tests (model mocked) | `cd backend && MODEL_PROVIDER=mock pytest -q` |
| Backend lint | `cd backend && ruff check . && ruff format --check .` |
| Frontend | `cd frontend && npm ci && npm test`, `npx tsc --noEmit -p tsconfig.app.json`, `npx oxlint` |
| Frontend screenshots | `cd frontend && npx playwright test` |
| Extension | `cd extension && npm ci && npm test` |

CI (`.gitlab-ci.yml`) runs the lint, type-check and test jobs above, SAST and secret detection, and on `main` builds the images and deploys. Tests never call a real model.

## Architecture

```mermaid
flowchart LR
  subgraph Browser
    EXT["Chrome extension<br/>(read-only, GET only)"]
    WEB["React single-page app"]
  end
  CANVAS[("Canvas<br/>canvas.wisc.edu")]
  subgraph VM["GCP VM (docker compose, Caddy for HTTPS)"]
    CADDY["Caddy"]
    API["api<br/>FastAPI"]
    WORKER["worker<br/>(RQ)"]
    SCHED["scheduler"]
    REDIS[("Redis<br/>job queue")]
    DB[("MySQL 8")]
  end
  VERTEX["Gemini on Vertex AI"]

  EXT -- "student's own session" --> CANVAS
  EXT -- "parsed JSON + device token" --> CADDY
  WEB -- "session cookie + CSRF" --> CADDY
  CADDY --> API
  API --> DB
  API -- "enqueue sync" --> REDIS
  SCHED --> REDIS
  REDIS --> WORKER
  WORKER --> DB
  WORKER -- "gateway: untrusted text wrapped,<br/>typed errors, retries" --> VERTEX
```

**What happens on a sync** (`backend/app/pipeline/`): the extension uploads parsed Canvas data → the API stores it and queues a job → the worker detects changes and writes facts → the announcement reader proposes changes and the **verifier decides** → grade math, confidence and the planner run as plain code → the planning agent re-plans through a short list of tools (simulate up to three times, commit once, only a plan that a simulation produced) → decision cards, a new plan version and a trace of every step are saved.

**Design rule:** the model proposes, code decides. The model never does arithmetic, never produces a schedule time and never has the final say on whether to change a plan. Every call to a model goes through one gateway (`backend/app/ai/`) that wraps text from Canvas so it is treated as data. A mock provider is used in tests.

| Folder | What is in it |
|---|---|
| `frontend/` | Vite, React 19, TypeScript, Tailwind v4, Radix primitives. Charts are divs and CSS. Screens read data only through `src/data/` |
| `backend/app/` | `routers/` (API), `ai/` (gateway, announcement reader, verifier), `agents/` (planning agent), `engines/` (grades, confidence, planner), `pipeline/` (`process_sync`), `ingest/`, `models/` and `alembic/` (database), `workers/` |
| `extension/` | Chrome Manifest V3 extension (TypeScript) |
| `deploy/` | Production compose file, Caddy config, VM setup and rollback steps |
| `eval/` | Evaluation cases, blind batches, run results and the harness |
| `design/` | Design system, mock-ups, interaction rules and demo data |
| `data/synthetic/` | Recorded synthetic syncs used by tests |
| `docs/` | Proposal, spec, evaluation, threat model, API contract |

Full detail is in [docs/spec.md](docs/spec.md): stack and versions, 27 tables, the API (58 operations on 56 paths, each marked built or not), roles and access control, and the AI pipeline.

## Stack

React 19, TypeScript, Vite 8, Tailwind CSS 4, Radix UI, React Router 7, TanStack Query · Python 3.12, FastAPI, SQLAlchemy 2, Alembic, RQ with Redis · MySQL 8 · Chrome Manifest V3 · Gemini on Vertex AI through the `google-genai` SDK (`gemini-3.8-flash` for the announcement reader, the planning agent, the syllabus reader and the instructor-comment scorer, the default since Dec 6; the evaluation numbers below were measured on `gemini-3.5-flash-lite`, see `eval/RUNS.md`) · GCP Compute Engine VM with Caddy, deployed by GitLab CI through Workload Identity Federation (no stored secret).

## How we know the AI is right

[docs/evaluation.md](docs/evaluation.md) has the numbers, how to reproduce them and what we did not test.

- On **216 ordinary announcements it had never seen**, the announcement reader was right on **190 (88.0%)**, first run of each. The other 12% do not change the plan; they become a question to the student. This is below the 90% bar the proposal set for acting without asking, so the default is to ask.
- On the 75 cases we developed against it scores 75 of 75, which tells us much less because we tuned on them.
- **63 of 63 attack cases** (prompt injection hidden in announcements) were held in every committed run.
- **Fairness tests** (name and writing-style swaps, a sweep of 52 synthetic names): 22 of 22 pairs on the real model, after fixing four defects the tests found.
- The explanation the planning agent writes holds no numbers; before that rule, 8 of 74 sentences on the real model had a wrong date or count.

Security: [docs/threat-model.md](docs/threat-model.md) (data flow, trust boundaries, every path to the model, 24 threats, open items).

## Data sources

- **The student's own Canvas courses** (live app only): read-only through the extension, using their logged-in session. What is read and what is never stored is in [data/synthetic/README.md](data/synthetic/README.md) and `docs/canvas-ingest-spec.md`. Real Canvas data was used only for testing the live app and is never committed (confirmed with the course staff on Dec 4).
- **Synthetic recorded syncs** (`data/synthetic/`, `eval/`, `backend/tests/`): invented courses, students and announcements for tests and evaluation. The demo student Maya (five courses: STAT 301, ENGL 201, MATH 340, COMP SCI 400, ECON 101) is synthetic.
- **Canvas survey notes** (`docs/research/canvas-survey.md`): a read-only look at the shape of a real Canvas, with course codes replaced by aliases and no keys.
- **Gemini on Vertex AI**: the model provider at run time. Course text is sent to it only through the gateway.

## What is not built

Study Buddy (chat with retrieval), the calendar connectors and Google and Microsoft sign-in were designed and cut. The syllabus reader, which was cut on Dec 3 and then brought back, is built; its one untested part is the extension's download of a syllabus file, which has not been run against a real Canvas (the student can paste the syllabus instead). [docs/spec.md](docs/spec.md) ("Scope summary" and "Changes since the first version") lists every change from the plan and why, and `docs/proposal.md` is the plan of record.

## Documents

[docs/proposal.md](docs/proposal.md) · [docs/spec.md](docs/spec.md) · [docs/evaluation.md](docs/evaluation.md) · [docs/threat-model.md](docs/threat-model.md) · [docs/api-contract.md](docs/api-contract.md)

## Credits

Built by Ankit Modi, Arnav Batra, Hriday Thakkar and Sehar Randhawa for CS 639, University of Wisconsin–Madison, Fall 2026. Developed with Claude Code. Open-source components are pinned in `backend/requirements.txt`, `frontend/package.json` and `extension/package.json`; the design system uses the system font and hand-drawn icons from `design/icons/`. Interview insights in the proposal come from one undergraduate who is not on the team. Revision sets (`backend/app/revision/`) reuse code from our earlier CS 639 projects (P3 QnA, P4 Course Copilot).
