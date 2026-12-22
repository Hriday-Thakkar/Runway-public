# Specification

**Final version, brought up to date on Dec 8 (the code on `main` after the demo video, MR !112; since the Dec 6 morning version it adds the syllabus reader A5 and A6, the class goal S5c and the Plan and At a glance polish F11 to F14).** The first version (Nov 25) described what we planned, from `docs/proposal.md`, the mock-ups in `docs/mockups/` and the API contract (`docs/api-contract.md`). This version says what is built, marks what is not, and lists every change in the last section. Sections that still describe a plan say so ("planned", "not built").

## Stack

| Part | Technology and version | Notes |
|---|---|---|
| Frontend | React 19, TypeScript, Vite 8, Tailwind CSS 4, Radix UI primitives (unstyled), React Router 7, TanStack Query 5. Versions are pinned in `frontend/package-lock.json` | Single-page app. System font only. Charts are hand-built with divs and CSS (no chart library). Design tokens and components follow `design/DESIGN.md` |
| Backend | Python 3.12, FastAPI, SQLAlchemy 2, Alembic, RQ (Redis queue) worker and scheduler. Versions pinned in `backend/requirements.txt` | Three processes from one image: `api`, `worker`, `scheduler`. The worker runs ingest, extraction, agents and calendar connectors so that a sync returns at once |
| Database | MySQL 8 | Includes embeddings for retrieval (stored as binary, ranked in Python) and MySQL full-text search. Redis is used only as the job queue |
| Browser extension | Chrome Manifest V3, TypeScript | Read-only reader of the student's own Canvas session. Sends parsed JSON to `POST /api/ingest/sync`, and the bytes of a syllabus file to `POST /api/ingest/files`, with a revocable device token. Never sends cookies or passwords, never writes to Canvas |
| Model provider and model | Gemini on Vertex AI through the `google-genai` SDK. **Built:** `gemini-3.8-flash` for the announcement extractor, the planning agent, the syllabus reader and the instructor-comment scorer (region `global`), the default since Dec 6 (the lead's decision; the evaluation numbers in this document were measured on `gemini-3.5-flash-lite` and have not been re-run in full on `gemini-3.8-flash`, see `eval/RUNS.md` Run 17). `text-embedding-005` is set up and smoke-tested, but nothing calls it yet because Study Buddy and retrieval are not built | Set by the lead on Dec 6 after `eval/RUNS.md` Run 15 and Run 17 measured it (on the last held-out batch it read 38 of 44 ordinary announcements against 39 of 44 for `gemini-3.5-flash-lite`, held all 30 attacks, and took about 19 seconds a case against 1.4) and set in configuration (`LLM_MODEL_EXTRACT`, `LLM_MODEL_AGENT`, `EMBED_MODEL`); nothing is hardcoded. Only one backend module imports the SDK |
| Hosting | One GCP Compute Engine VM (`e2-medium`) running docker compose, Caddy for HTTPS. The VM's service account calls Vertex AI | GitLab CI deploys `main` using Workload Identity Federation (no stored secret). Runtime secrets live only in the server's `.env` |
| Test data | The student's real Canvas courses (read-only, live app); synthetic recorded syncs for tests and the replay fallback; synthetic calendar accounts | The repo and tests hold synthetic data only. The live app may read real Canvas records for testing: the professor confirmed (Dec 4) that real Canvas data may be used for testing as long as it is never committed to the codebase |

## Data model

33 tables are described here and **27 are built** (`backend/app/models/`, migrations `0001` to `0006`): the first 20 (`0001`), two columns for Canvas's own grade (`0002`), `shares`, `view_log` and `supporter_notes` (`0003`), `course_staff`, `course_documents`, `external_links` and `date_conflicts` plus the Canvas survey columns (`0004`), the signal columns of `confidence_snapshots` (`0005`) and the syllabus columns of `courses` (`0006`). Migrations `0005` and `0006` add columns only, so the table count is unchanged. `buddy_messages`, `buddy_proposals`, `oauth_accounts`, `calendar_connections`, `calendar_events` and `chunks` are **not built**: they are the draft for Study Buddy, calendar sign-in and retrieval, which were cut (see the last section).

Every student-owned table carries `user_id`, and every query is scoped by it (`backend/app/models/repo.py`). A child row's required parent is a foreign key on `(parent id, user_id)`, so it cannot belong to another student; optional links are plain foreign keys. Times are stored as UTC. Deleting a user deletes all their rows.

```mermaid
erDiagram
  users ||--o{ courses : owns
  users ||--o{ devices : pairs
  users ||--o{ syncs : sends
  users ||--o{ plan_versions : has
  users ||--o{ decision_cards : receives
  users ||--o{ shares : grants
  courses ||--o{ assignment_groups : has
  courses ||--o{ assessments : has
  courses ||--o{ announcements : has
  courses ||--o{ course_files : has
  courses ||--o{ course_staff : has
  courses ||--o{ course_documents : has
  courses ||--o{ external_links : has
  assessments ||--o{ date_conflicts : has
  courses ||--o{ confidence_snapshots : has
  assessments ||--o{ submissions : has
  submissions ||--o{ feedback_comments : has
  syncs ||--o{ changes : produces
  changes ||--o{ facts : yields
  facts ||--o{ decision_cards : explains
  plan_versions ||--o{ plan_blocks : contains
  shares ||--o{ view_log : records
  shares ||--o{ supporter_notes : carries
  agent_runs ||--o{ agent_steps : traces
```

| Table / collection | Fields | Relations |
|---|---|---|
| `users` | id, email (unique), password_hash, name, role (`student`, `supporter`, `admin`), timezone, year, major, autonomy (`ask_first`, `do_and_tell`), plain_backdrop, created_at | Owns most tables |
| `sessions` | id, user_id, token_hash (unique), csrf_token, expires_at | user |
| `oauth_accounts` | id, user_id, provider, subject, refresh_token_encrypted | user |
| `devices` | id, user_id, name, token_hash (unique), last_seen_at, revoked_at | user |
| `pair_codes` | code_hash, user_id, expires_at, used_at | user |
| `courses` | id, user_id, canvas_course_id, key, code, name, short_name, instructor, term, term_start, term_end, color_key, goal_letter, goal_pct, syllabus_text, grading_scale, syllabus_context, syllabus_hash, time_zone, term_source, apply_assignment_group_weights, canvas_current_score, canvas_current_grade; unique (user_id, canvas_course_id) and (user_id, key) | user; has groups, assessments, announcements, files |
| `assignment_groups` | id, user_id, course_id, canvas_id, name, weight_pct, rules (JSON: `drop_lowest`, `drop_highest`, `never_drop`); unique (course_id, canvas_id) | course |
| `assessments` | id, user_id, course_id, group_id, canvas_id, name, type (`quiz`, `essay`, `project`, `exam`, `final`, `other`), due_at, canvas_due_at, moved_from, points_possible, status, due_source, omit_from_final_grade, unlock_at, lock_at, submission_types; unique (course_id, canvas_id) | course, group |
| `submissions` | id, user_id, assessment_id (unique), score, submitted_at, graded_at, class_mean | assessment |
| `feedback_comments` | id, user_id, submission_id, author, text | submission |
| `announcements` | id, user_id, course_id, canvas_id, title, body, author, posted_at, posted_at_source, author_canvas_id, content_hash, previous_hash, is_section_specific, attachments, links, has_images, state (`new`, `processed`, `held`); unique (course_id, canvas_id) | course |
| `course_files` | id, user_id, course_id, canvas_id, display_name, text; unique (course_id, canvas_id) | course |
| `course_staff` | id, user_id, course_id, canvas_user_id, name, role, role_label, first_seen_at; unique (course_id, canvas_user_id) | course. Who teaches the course, to tell an instructor's post from anyone else's. Rows are only added |
| `course_documents` | id, user_id, course_id, canvas_key, purpose, title, source, status, text, content_hash, fetched_at; unique (course_id, canvas_key) | course. A syllabus or other course page kept as text for the syllabus extractor (`backend/app/ai/syllabus.py`); `canvas_key` `student_paste` is the syllabus the student pasted in, which a Canvas sync never replaces |
| `external_links` | id, user_id, course_id, title, url, kind | course. A link found in a course that leads outside Canvas; recorded, never followed |
| `date_conflicts` | id, user_id, assessment_id, announcement_id, announcement_due_at, canvas_due_at, quote, state, chosen_at | assessment, announcement. An announcement says one date and Canvas another (table built; the pipeline does not write it yet) |
| `chunks` | id, user_id, course_id, source_type, source_id, text, embedding, FULLTEXT index on text | course; source row |
| `syncs` | id, user_id, device_id, received_at, payload_hash, status, log (JSON) | user, device |
| `changes` | id, user_id, sync_id, kind (`grade_posted`, `due_moved`, `announcement`, `new_file`), entity_type, entity_id, before (JSON), after (JSON) | sync |
| `facts` | id, user_id, change_id, kind, assessment_id, value (JSON), quote, source_type, source_id, verified, held_reason, certainty, status (`active`, `reverted`, `held`, `pending_answer`), created_at | change; assessment |
| `confidence_snapshots` | id, user_id, course_id, value (the planning confidence), label, runway_value (Runway's own, the spec's `ai_confidence`), student_value, reasons (JSON), created_at, config_version, sync_id, signals (JSON: each signal's value or null, the weights used, the signals dropped, the score before shrinkage), evidence (JSON: instructor-comment quotes); append-only (migration `0005`) | course |
| `plan_versions` | id, user_id, version_no (unique per user), reason, is_current, snapshot (JSON, the planner's whole plan), created_at | user |
| `plan_blocks` | id, user_id, plan_version_id, block_key, course_id, assessment_id, title, starts_at, ends_at, why_text, done, skipped | plan version |
| `calendar_connections` | id, user_id, provider, token_encrypted, status | user |
| `calendar_events` | id, user_id, connection_id, title, starts_at, ends_at | connection |
| `decision_cards` | id, user_id, kind, state, course_id, fact_id, title, explanation_text, explanation_state, numbers_checked, changed, effects (JSON), quote_text, source_ref, source_label, certainty, answer, plan_from, plan_to (version numbers), created_at, read_at | user, fact |
| `agent_runs` | id, user_id, trigger, started_at, finished_at, result, input_tokens, output_tokens, latency_ms, cost | user |
| `agent_steps` | id, user_id, run_id, n (unique per run), kind (`model`, `tool`, `refused`), name, input_summary, output_summary | run |
| `shares` | id, student_id, supporter_id (empty until accepted), invite_email, relationship (`Parent`, `Advisor`, `Tutor`), scopes (JSON), status (`pending`, `active`, `revoked`), invite_token_hash (unique, cleared once used), created_at, revoked_at | student, supporter |
| `view_log` | id, share_id, event (`viewed`, `accepted`, `revoked`), at | share |
| `supporter_notes` | id, share_id, text, created_at, read_at | share |
| `buddy_messages` | id, user_id, role, text, sources (JSON), created_at | user |
| `buddy_proposals` | id, user_id, from_hours, to_hours, moves (JSON), status, saved_as_version | user |

## API

Every endpoint the backend provides or planned, with request and response shapes in `docs/api-contract.md`. **Priority** is `Slice` (needed for the Dec 1 vertical slice), `Must` or `Should` (see the cut line in `docs/build-plan.md`). **Status** is checked against the running app's route list (`GET /openapi.json`): **Built** or **Not built**. If the table and the contract disagree, fix both in the same merge request.

| Method | Path | What it does | Who can call it (role) | Priority | Status |
|---|---|---|---|---|---|
| GET | `/health` | `{ "status": "ok", "database": "ok", "queue": "ok" }` (`queue` is `"inline"` without Redis); 503 with `"error"` for each failed check | Public | Slice | Built |
| POST | `/api/auth/register` | Create a student account: `{ email, password, name }`. Supporters join only through an invite | Public | Slice | Built |
| POST | `/api/auth/login` | `{ email, password }` sets the session cookie | Public | Slice | Built |
| POST | `/api/auth/logout` | Ends the session | Any signed-in user | Slice | Built |
| GET | `/api/auth/me` | Who am I: user, role, `csrfToken`, sync status | Any signed-in user | Slice | Built |
| GET | `/api/auth/google`, `/api/auth/microsoft` | OAuth sign-in start and callback | Public | Should | Not built |
| POST | `/api/extension/pair-code` | Returns a short-lived code to type into the extension | Student | Slice | Built |
| POST | `/api/extension/pair` | `{ code, deviceName }` returns `{ deviceToken }` once | Public (pairing code) | Slice | Built |
| GET | `/api/extension/devices` | Paired devices, last seen | Student | Slice | Built |
| GET | `/api/extension/status` | The device and the sync state the extension's popup shows | Extension device token | Slice | Built |
| DELETE | `/api/extension/devices/{id}` | Revoke a device ("Remove anytime") | Student | Must | Built |
| POST | `/api/ingest/sync` | The extension's parsed Canvas payload (below). Returns `202` with a `syncId`; the worker does the rest | Extension device token | Slice | Built |
| GET | `/api/sync/{syncId}` | Progress for the first-sync screen: log lines and a done flag | Student | Slice | Built |
| GET | `/api/home` | Everything on Home in one call | Student | Slice | Built |
| GET | `/api/classes` | All classes with grade, goal, label, next item | Student | Slice | Built |
| GET | `/api/classes/{key}` | Class page: hero, Why panel, what to study, coming up, confidence | Student | Slice | Built |
| POST | `/api/ingest/files` | The bytes of one syllabus file (PDF or Word, up to 10 MB) from the extension; query `courseId` (Canvas's id), `fileId`, `name`; device token; the text is extracted and kept, the bytes are not; 202 `{ status, fileStatus }` | Device | Slice | Built |
| PUT | `/api/classes/{key}/goal` | `{ "letter": "A" \| "AB" \| "B" \| "BC" \| "C" }` (S5c): the grade the student aims for in one class. The server derives the percent from the letter on that class's own scale, scores the class again, re-plans, and returns `{ goal, confidence }`. A letter the class's scale lacks is 400; clearing a goal is not supported | Student | Must | Built |
| PUT | `/api/classes/{key}/syllabus` | `{ "text": "..." }` (up to 60,000 characters): a syllabus the student pasted in for a class whose syllabus Runway could not read; kept as a document, read like any other, 202 | Student | Slice | Built |
| PUT | `/api/classes/{key}/confidence` | `{ "student": 0.85 }`, the student's own confidence; adds a snapshot (history is append-only), re-plans with the new planning value, and returns the blend | Student | Slice | Built |
| GET | `/api/sources/{id}` | The source behind any derived number (announcement, gradebook item, feedback) with the quoted text, for the side drawer | Student | Must | Built |
| GET | `/api/plan?week=2026-11-30` | Week grid: blocks, calendar events, deadlines, banner, version | Student | Slice | Built |
| GET | `/api/plan/term` | Busyness for every week of the term (Week / Term toggle) | Student | Must | Built |
| GET | `/api/plan/glance?week=2026-11-30` | Week at a glance: prep lanes, due tiles, overlap per day | Student | Must | Built |
| POST | `/api/plan/glance/preview` | `{ week, confidenceOverrides: { "ENGL": "Strong" } }` returns lanes as if those labels were true. **Never changes the real plan** | Student | Must | Built |
| GET | `/api/plan/versions` | Plan history | Student | Must | Built |
| POST | `/api/plan/versions/{v}/restore` | Make an earlier version current. Body `{ "basedOnVersion": "v15" }` | Student | Must | Built |
| POST | `/api/plan/blocks/{id}/done` | Mark a block done (or `{ "done": false }`) | Student | Must | Built |
| POST | `/api/plan/blocks/{id}/skip` | "Skip and re-plan": the planner moves or drops it quietly | Student | Must | Built |
| POST | `/api/plan/blocks/{id}/move` | `{ "startsAt": "…" }`; rejected with 409 if it hits a calendar event or passes the due date | Student | Must | Built |
| GET | `/api/plan/free-slots?week=…` | Free slots for "Add time back" | Student | Must | Built |
| GET | `/api/notifications?tab=needs-you` or `updates` | Cards for each tab, newest first | Student | Slice | Built |
| GET | `/api/decisions/{id}` | One card | Student | Slice | Built |
| POST | `/api/decisions/{id}/undo` | Undo the plan change, keep the new date | Student | Slice | Built |
| POST | `/api/decisions/{id}/redo` | Redo whatever was undone or reverted | Student | Slice | Built |
| POST | `/api/decisions/{id}/revert-date` | "Undo date too": revert the fact **and** the plan. Body `{ "confirm": true }` | Student | Slice | Built |
| POST | `/api/decisions/{id}/answer` | For `question` cards: `{ "answer": "yes" }` or `{ "answer": "no" }`. Calling again changes the answer ("Change answer") | Student | Slice | Built |
| POST | `/api/notifications/{id}/read` | Moves a resolved item to Updates after the student leaves the page | Student | Must | Built |
| POST | `/api/buddy/messages` | `{ "text": "What do I need on the final?" }`; the reply streams as Server-Sent Events | Student | Should | Not built |
| GET | `/api/buddy/suggestions` | The suggestion chips | Student | Should | Not built |
| POST | `/api/buddy/proposals/{id}/apply` | Apply a plan change the Buddy proposed. Returns the new version | Student | Should | Not built |
| POST | `/api/buddy/proposals/{id}/cancel` | Drop it | Student | Should | Not built |
| GET | `/api/settings` | Connections, autonomy level, backdrop, what is stored | Student | Must | Built |
| PATCH | `/api/settings` | Change autonomy (`ask_first` or `do_and_tell`) or the page backdrop | Student | Must | Built |
| GET | `/api/calendar/connections` | Connected Google or Microsoft calendars | Student | Should | Not built |
| POST | `/api/calendar/connect` | Start calendar OAuth | Student | Should | Not built |
| DELETE | `/api/calendar/connections/{id}` | Disconnect | Student | Should | Not built |
| GET | `/api/data/export` | Download everything Runway stores for this student | Student | Must | Built |
| POST | `/api/data/delete` | `{ "confirm": "DELETE" }` deletes all of the student's data | Student | Must | Built |
| GET | `/api/sharing` | Supporters, their scopes, last viewed, and the view log | Student | Must | Built |
| POST | `/api/sharing/invites` | `{ email, relationship, scopes: ["status"] }` where `relationship` is `Parent`, `Advisor` or `Tutor`. `status` is the default; `grades` is a separate opt-in | Student | Must | Built |
| PATCH | `/api/sharing/supporters/{id}` | Change scopes | Student | Must | Built |
| DELETE | `/api/sharing/supporters/{id}` | Revoke; adds "You stopped sharing with Mom" to the log | Student | Must | Built |
| POST | `/api/invites/{token}/accept` | A supporter accepts an invite (creates or links their account) | Public | Must | Built |
| GET | `/api/supporter/students` | Roster of students who shared, with only the scopes each shared | Supporter | Must | Built |
| GET | `/api/supporter/students/{id}/summary` | Label words, busy weeks, and the AI brief (below). Logs a view | Supporter | Must | Built |
| POST | `/api/supporter/students/{id}/notes` | `{ "text": "…" }`; appears in the student's Notifications > Updates ("Mom left you a note") | Supporter | Must | Built |
| GET | `/api/admin/stats` | Runs today, finished %, latency p50 and p95, tokens, cost, held count | Admin | Must | Built |
| GET | `/api/admin/runs?limit=25&cursor=…` | Recent runs: id, hashed student id, trigger, result, time | Admin | Must | Built |
| GET | `/api/admin/runs/{id}` | The numbered trace; refused steps start with `REFUSED` | Admin | Must | Built |
| GET | `/api/admin/held` | Extractions held for review, each with "Held because: …" | Admin | Must | Built |
| POST | `/api/admin/held/{id}/release` | Apply the extraction; logs who released it | Admin | Must | Built |
| POST | `/api/admin/held/{id}/discard` | Discard it | Admin | Must | Built |
| GET | `/api/admin/usage` | Model usage by day | Admin | Should | Built |
| GET | `/api/admin/evals` | Latest results from `eval/results.json` | Admin | Must | Built |
| GET | `/api/admin/users` | Users and roles | Admin | Should | Built |

**Built:** 58 operations on 56 paths (the route list of the running app, `/health` included, counted from the router files on Dec 8), and 9 of the 67 planned operations are **not built**: Google and Microsoft sign-in (2), Study Buddy (4) and calendar connections (3). (The Dec 6 version said 65 planned; it counted the sign-in row once, and 57 built plus 9 not built was 66.) Data export and delete (B5), settings read and write and notification mark-as-read (B5b), and the class goal (S5c) are built.

## Screens

Every screen, in the order of the main workflow. Mock-ups are static images with fake data; the built screens follow `design/DESIGN.md` and `design/INTERACTIONS.md`.

| # | Screen | Role(s) | Mock-up | What the user does there |
|---|---|---|---|---|
| 1 | Sign in and connect | Student | `docs/mockups/01-connect.png` | Creates an account, installs and pairs the extension, watches the first sync. Connecting a calendar is not built |
| 2 | Home | Student | `docs/mockups/02-home.png` | Answers a pending question, reads per-class status, what is due, this week's hours, and today's plan changes with Undo |
| 3 | Class page | Student | `docs/mockups/03-class-stat301.png` | Reads grade trend and the **Why** panel with sources, sees topics to review, sets their own confidence and the grade they aim for (S5c), reads what Runway took from the syllabus or pastes one in (A5) |
| 4 | Plan (day by day) | Student | `docs/mockups/04-plan.png` | Sees study blocks and their reasons, week by week (arrows and "This week"); marks one done, skips or moves it; restores an earlier plan version |
| 5 | Week at a glance | Student | `docs/mockups/04b-week-at-a-glance.png` | Sees prep windows and the days where too much overlaps; previews a what-if |
| 6 | Notifications | Student | `docs/mockups/05-notifications.png` | Reads decision cards, clicks Undo, answers a question Runway was unsure about |
| 7 | Study Buddy (**not built**, cut Dec 3) | Student | `docs/mockups/06-study-buddy.png` | Asks about grades or course policy; approves or cancels a lighter-week proposal |
| 8 | Settings and sharing | Student | `docs/mockups/07-settings-sharing.png` | Manages connections and autonomy, invites a supporter with chosen scopes, reads the view log, deletes data |
| 9 | Supporter roster | Supporter | `docs/mockups/08a-supporter-roster.png` | Sees the students who shared, with only the scopes each shared |
| 10 | Supporter student summary | Supporter | `docs/mockups/08b-supporter-summary.png` | Reads the AI brief, sees busy weeks, leaves a note |
| 11 | Admin console | Admin | `docs/mockups/09-admin.png` | Reviews run traces, releases or discards held extractions, reads evaluation results |

**Built (checked Dec 8):** screens 1 to 6, 8, 9, 10 and 11 exist in `frontend/src/screens/` (sign in and register, connect, home, classes and the class page, plan, week at a glance, notifications, settings and sharing, supporter roster and summary, admin). Study Buddy (screen 7) is **not built** (cut on Dec 3). The backend for every built screen now exists: the nine admin routes (B3), sharing and supporter (B2), the plan and decision routes, settings (autonomy, backdrop and what is stored) and marking a notification read (B5b), and data export and delete (B5). Every module in `frontend/src/data/` now calls the real API (S5, merged); the demo data layer is used only when the app is started with `VITE_DEMO=1`. Since Dec 6 the class page also has the goal card (S5c) and the "From your syllabus" card (A5), and Plan and At a glance step week by week with arrows, show a week that has deadlines but no study blocks, number the sessions of one item ("1 of 3") and say "This week is over" for a past week (F11 to F14).

Known differences between the mock-ups and the plan (fixed in the built screens): the email connector was dropped for privacy and scope, and the provider is Gemini on Vertex AI.

## Roles and access control

- **Roles:**
  - **Student** sees and changes only their own courses, plan, cards, settings and sharing (and, if it is built later, Study Buddy).
  - **Supporter** (parent, advisor or tutor) sees a student only through an active share and only the scopes the student chose. They can leave a note. They cannot change anything.
  - **Admin** sees run traces, held items, usage and evaluation results. Students appear only as hashed IDs.
- **How the backend enforces it on each request:**
  1. Browser requests carry an HttpOnly session cookie (Secure, SameSite=Lax, 7 days; only its hash is stored); unsafe methods also need an `X-CSRF-Token`, checked for the whole app. Passwords are argon2 hashes, and sign-in and sign-up attempts are rate limited. Routes check roles with `require_role` (`backend/app/auth/`). The extension uses a hashed, revocable device token that can call only the ingest and status endpoints.
  2. Every repository function takes the signed-in `user_id`. A resource that belongs to someone else returns **404**, not 403, so IDs cannot be probed. Every router that takes an id ships with a cross-user test; settings, data export and the admin routes take no student id, so wrong-role tests cover them instead (`docs/threat-model.md`, section 5).
  3. Supporter responses are built from the share's scopes: a field outside the scopes is **absent** from the response, not hidden by the UI. Grades are a separate opt-in. Study Buddy chats, instructor feedback and emails are never shareable. Every supporter view writes a row to `view_log`, which the student can read.
  4. Admin endpoints (built, B3) check the role on every route and never return student course data; a student appears only as a short keyed hash (HMAC with `RUNWAY_ID_HASH_KEY`; until that key is set on the VM a built-in key is used, see `docs/threat-model.md`, section 6).
  5. The model's tools are bound to the signed-in student and have no way to reach Canvas, the open web or another user (see AI pipeline).

## AI pipeline

- **What the model does in the main workflow:**
  1. Reads course text into facts. **Built:** schedule changes from announcements ("we're pushing the midterm to next Wednesday"); a strength score for each instructor comment on graded work (signal F of the confidence score: `backend/app/ai/feedback.py`, with the same untrusted-text rules; the model reads the comment and returns a number and a quote, and code does the arithmetic); and, from each class's syllabus (A5, A6: `backend/app/ai/syllabus.py`), the class's own letter-grade boundaries, grade weights, dates and policies, each with a quote the code checks. A syllabus can come from the Canvas Syllabus tab and course pages, from a PDF or Word file the extension downloads from the student's own Canvas, or from text the student pastes in. **Not built:** weak topics from instructor comments.
  2. Decides what a change means: which assessment an announcement is about, whether it matters, and which planning strategy fits.
  3. Explains each decision in plain words and answers free-form questions from the student's own data and materials.
  
  Grade math, the confidence formula, busyness and the scheduler are ordinary code that the model calls as tools. The model never does arithmetic and never produces a schedule time.
- **Unit 2 techniques:**
  - **Structured output the application acts on:** the announcement, syllabus and feedback extractors (all built) return fixed JSON schemas. Example for announcements: a list of changes, each with `type` (`date_change`, `new_assessment`, `cancellation`, `none`), an assessment reference, a new date, an exact `quote` and a `certainty`.
  - **Tool calling in an agent loop:** the Planning Agent (built) calls tools (below) under a step limit and a per-tool policy check. Study Buddy was designed to use the same tools and is not built.
  - **Retrieval (RAG): planned, not built.** The design was to embed each student's announcements and course files and rank them in Python with MySQL full-text search, for course questions with citations. It was cut with Study Buddy on Dec 3, so the application uses two Unit 2 techniques (structured output and tool calling).
- **Prompts (summary):**
  - Extractors: a system prompt that says the text is untrusted data, forbids following instructions inside it, and asks only for the schema.
  - Planning Agent: a system prompt with the student's verified facts and the new change; asks for a strategy, calls tools, then writes a short explanation.
  - Study Buddy (not built): answers only from tool results and retrieved chunks, cites sources, never discusses stress or wellness beyond the safety reply.
- **Tools the model can call, and what each may do:**

  | Tool | Used by | May do |
  |---|---|---|
  | `get_course_state` | Planning Agent, Study Buddy | Read this student's grades, assessments, facts |
  | `get_confidence` | both | Read the computed confidence and its reasons |
  | `get_weekly_load` | both | Read busyness and free time |
  | `simulate_plan` | both | Run the scheduler on a proposal and return a token and the result. Changes nothing |
  | `commit_plan` | Planning Agent; Study Buddy only after the student says yes | Save a plan version. Accepts only a token from `simulate_plan` in the same run |
  | `search_course_materials` | Study Buddy (not built) | Retrieve this student's chunks |
  | `grade_needed` | Study Buddy (not built) | Compute the grade needed on a final |

  Limits per run: 10 steps, 3 simulations, 1 commit. Every tool call is logged as an `agent_steps` row. No tool can reach Canvas, the web or another user.
- **Output schema, and how the application checks the output before acting on it:** the verifier runs in code on every extracted fact:
  - the `quote` exists in the source text, and the fact keeps the announcement's own words, not the model's copy;
  - the date is recomputed in code from the quoted words and must equal the model's guess (a bare "midnight", a weekday that does not match its date, or a weekday alone that lands before the current due date is not read and asks);
  - the date falls inside the term and after the post;
  - a change matches exactly one assessment, and the quote names it;
  - certainty is above 0.8, and hedged or conditional wording asks;
  - instruction-like text anywhere in the post, title or an assessment name holds the item for review.

  One repair pass: when the first answer asks only because the model copied its evidence badly, the model gets one more try, and the second answer is used only if the verifier acts on exactly the same new dates as the first. Details are in `backend/app/ai/VERIFIER.md`.

  A fact with low certainty or a failed check becomes a **question to the student** instead of a plan change. The planning agent's explanation may hold no number at all (no digits, dates or number words): every date and count on a card comes from code fields, and a sentence that carries one is not shown (the number guard). The plan changes only through `commit_plan`.
- **Guardrails against prompt injection through each input path:**

  | Path | Guardrail |
  |---|---|
  | Announcements, syllabi, instructor comments, file names | Wrapped and labeled as untrusted data; extractors can only fill schema fields; the verifier holds instruction-like text and the admin can see it |
  | Syllabus files (PDF or Word text from Canvas) and a syllabus the student pastes in | Same wrapping, one untrusted block per chunk; the whole text is scanned for instruction-like wording before any model call, and a hit holds the syllabus; every fact must quote the syllabus word for word (`docs/threat-model.md`, section 3.3) |
  | Calendar event titles | Same wrapping; titles are used only for time blocking and never reach an instruction position. No calendar connector is built, so this path is closed today |
  | Retrieved chunks | Planned, not built (no retrieval): same wrapping inside Study Buddy; answers need citations to retrieved sources |
  | Study Buddy input | Planned, not built: tools bound to the signed-in student and policy-checked; cannot reach another user or Canvas; plan changes need the student's yes |
  | Supporter notes | Shown as text to the student; not passed to the model |

  The evaluation set holds 24 attack cases tagged `security` (`eval/cases.jsonl`) and 39 more in the blind batches; results are in `docs/evaluation.md`.
- **Behavior when the model is slow, wrong or unavailable:** calls time out and retry once. Then the planner runs in code with default settings and posts a card marked "Basic update" saying the AI was unavailable. Unread announcements stay queued until the model returns. The dashboard and plan keep working. Study Buddy shows "try again shortly". A wrong or unverifiable extraction never changes the plan.
- **Where a person can see why the AI decided something, and override it:**
  - Every decision card shows what Runway noticed, why, what changed and the exact quote, with an **Undo** button (built, S3). Undo saves a new plan version that is an exact copy of the earlier one, so no version is ever edited; **Undo date too** puts the date and the plan back; each can be redone, and a repeated click changes nothing. If the plan changed in the meantime (another change, a skip, a move), the button answers `409 plan_conflict` and writes nothing.
  - A question card ("Is Quiz 8 moving to Thu Dec 10?") is answered Yes or No, and the answer can be changed. A **Yes** applies a change only when Runway had a verified proposal (the student chose "ask me first"); when Runway was unsure and had no date, Yes records the answer and changes nothing, and the card says so.
  - The student can move or skip any study block and see the free time (S4d); the plan keeps a quiet note of what it did.
  - Home and the class page show a **Why** panel with the signals and sources behind every confidence label.
  - The student can set their own confidence on the class page (the plan uses the average), answer the questions Runway is unsure about, and choose "ask me first" or "do and tell me" in Settings (`PATCH /api/settings`, B5b; the pipeline reads this setting).
  - Runway never writes to Canvas, never touches the student's own calendar events, and never contacts anyone.

## Acceptance criteria

| Feature | Done when |
|---|---|
| Accounts and three roles | A student can register and sign in with email and password; supporter and admin accounts exist; a student requesting another student's resource gets 404; a supporter requesting a student who has not shared gets 404 |
| Canvas extension and sync | The extension pairs with a device token, reads the student's real Canvas courses read-only, and posts a sync every 30 minutes and when Canvas opens. Replaying a recorded payload fills the tables. The extension never sends cookies or passwords, and the student can revoke it |
| Change detection | Two consecutive syncs where a grade is posted, a due date moves, an announcement appears or a file is added create the matching `changes` rows |
| AI extraction and verifier | The announcement extractor returns the right change type, assessment and date, with a quote found in the text, on at least 90% of the labeled announcement cases before it may act on its own. A hostile announcement changes nothing and is held for review |
| Confidence, busyness and planner | Code returns a confidence per class from the formula in `docs/confidence-spec.md` (its six test vectors reproduce to within 0.005), and a plan with no block after its due date or on a calendar event. A weaker class starts earlier (lead time `base * (1 + 3 * (1 - confidence))`). Habit signals carry at most 7% of the score, so they alone never label a class "Needs attention" |
| Planning Agent and decision cards | After a "moved exam" sync, a decision card appears with the quote and the new date, and the plan moves from v14 to v15. **Undo** restores v14 exactly; **Redo** restores v15. An unclear announcement produces a question card and changes nothing. The agent never calls a tool outside its list |
| Core screens | Home, Plan, Week at a glance, Class page with Why panel, and Notifications render from live data, match the mock-ups at 1440 px, work by keyboard, and show a "not everything fits" banner only when something was cut or moved |
| Supporter sharing, supporter view and admin console | Sharing is off by default and `status` is the default scope; the supporter sees only shared scopes; every view appears in the student's log; the student can revoke at any time. The admin console lists runs with traces, held extractions (release or discard) and the latest evaluation results |
| Evaluation, threat model, fairness, delete-my-data | `eval/cases.jsonl` has at least 15 cases (75 built, 24 tagged `security`) and `eval/results.json` covers them; `docs/threat-model.md` and `docs/evaluation.md` exist; name and writing-style swaps score within 0.05; "Delete everything" removes every row for the student |
| Study Buddy (should have) | Every number in an answer matches a tool result and every course answer cites a source; a lighter-week proposal changes the plan only after the student says yes; a crisis message gets the safety reply with no plan actions |

### Status on Dec 8

| Feature | Status |
|---|---|
| Accounts and three roles | Built: sign-in, roles, cross-user 404 tests, sharing and supporter endpoints, and the nine admin endpoints (B3) |
| Canvas extension and sync | Built: extension, pairing, `POST /api/ingest/sync`, recorded syncs and the replay script. Not tested here against a live Canvas |
| Change detection | Built (`backend/app/ingest/changes.py`) |
| AI extraction and verifier | Built and evaluated. **The 90% bar is not met on unseen text: 88.0% (`docs/evaluation.md`)**, so a miss asks the student instead of acting. Attacks: 63 of 63 held. The syllabus extractor is built (A5, A6): on the invented syllabus set (`eval/syllabus/`) `gemini-3.8-flash` scored 23 of 27 ordinary cases as scored (three of the four misses were an answer key that left out "F = 0", since corrected; one is a missing weight), kept no wrong fact and survived 8 of 8 attacks (`eval/syllabus/RESULTS.md`, one run, invented text); five real syllabi were also read by hand-check, and no real Canvas crawl of syllabus files has been run |
| Confidence, busyness and planner | Built as plain code with tests (`backend/app/engines/`). The confidence formula follows `docs/confidence-spec.md` (`docs/confidence-audit.md` lists what matched and what was rebuilt); class standing (Canvas gives only the class mean) and the stress signal (no Study Buddy) have no data yet, and their weight goes to the grade |
| Planning Agent and decision cards | Built: `process_sync` writes the fact, the card and the new plan version, with the code fallback ("Basic update"). **Undo, redo, revert-date and answer are built and merged (S3, MR !73)**: each is idempotent, an undo restores the earlier plan block for block (checked on the seeded demo plan, v14 and v15), and another student's card returns 404. Skip, move, free slots and the glance preview are built (S4d, MR !77) |
| Core screens | Built and wired to the real API (S5); the demo data layer runs only with `VITE_DEMO=1`. Every route a built screen calls exists, so no built screen shows an error for a missing route |
| Supporter sharing, supporter view and admin console | Sharing, supporter views and the admin routes (stats, runs with traces, held items with release and discard, usage, evaluation results, users) are built, and their screens call them (S5) |
| Evaluation, threat model, fairness | Done: `eval/` (75 cases plus 295 blind), `docs/evaluation.md`, `docs/threat-model.md`, fairness tests. Delete-my-data is built (`POST /api/data/delete`, B5, with `GET /api/data/export`), and so are the Settings read and write routes (B5b) |
| Syllabus reading and class goal (added after the first version) | Built: the syllabus extractor and the "From your syllabus" card (A5), syllabus files from Canvas (A6) and the pasted syllabus; the goal card and `PUT /api/classes/{key}/goal` (S5c). Not run against a real Canvas: the download of a syllabus file from the extension |
| Study Buddy | Not built (cut Dec 3) |

## Scope summary

Counts of what is built (`main` on Dec 8, after the demo video), compared with the floor for a team of four (requirements.md, T4). Planned counts from the first version are in the last column.

| Measure | Floor for your team size | Your count | Where to see them |
|---|---|---|---|
| Team size | — | 4 | — |
| Screens in the main workflow | 6 | 10 built (11 planned) | Screens table |
| User roles | 3 | 3 (student, supporter, admin) | Roles section |
| Tables or collections | 7 | 27 built (33 described) | Data model table, `backend/app/models/` |
| Working API endpoints | 18 | 58 operations on 56 paths built (67 operations planned), including the five decision routes (S3), the four plan routes that need the planner (S4d), data export and delete (B5), settings and mark-as-read (B5b), the syllabus paste and file upload (A5, A6) and the class goal (S5c) | API table, `GET /openapi.json` |

## Changes since the first version

What changed from the plan, and why. The Canvas and API entries follow below.

- **Cuts (Dec 3).** Study Buddy, retrieval and embeddings are not built, so the application uses two Unit 2 techniques (structured output and tool calling) instead of three. The syllabus extractor (A5) was un-cut on Dec 3 and is built (next entry). The calendar connectors and Google and Microsoft sign-in were also not built (the calendar tables and routes above are the unbuilt draft). The email connector was dropped for privacy and scope.
- **Syllabus extractor (A5, Dec 6).** Each class's syllabus is found (the Syllabus tab, the front page, a Pages and a Files search for "syllabus", "grading" and "course info", the module pages, and the student's paste when the syllabus is a PDF or lives elsewhere) and read by the model in `backend/app/ai/syllabus.py`. What survives verification (every fact quotes the syllabus word for word, every number is inside its quote, the letter scale falls as the letters go down, a date falls inside the term) is stored on the course: `grading_scale` (the class's own letter boundaries) and `syllabus_context` (weights, dates, policies). The class card and Home show where the grade sits on that class's own scale ("B · 1.4 points above the B line · 3.6 to AB (88%)"); the class page has a "From your syllabus" card. Canvas stays the record: a different syllabus date is shown, never applied. An instruction-like syllabus is held. The syllabus has its own model setting, `LLM_MODEL_SYLLABUS` (`eval/syllabus/RESULTS.md`). Migration `0006`.
- **Syllabus files (A6, Dec 6).** After a full sync the extension finds a class's syllabus file (a PDF or Word file named for the syllabus, or the one the Syllabus tab links to; never a formula sheet, rubric or reading list), downloads it with one GET from the student's own session and sends the bytes to `POST /api/ingest/files` (device token only, 10 MB, six files a class). The backend reads the text (`backend/app/ingest/filetext.py`: PDF, Word, text, HTML; a scan with no text layer or a locked PDF gives none), keeps the text and not the bytes, and the syllabus reader prefers it to page text. A pasted syllabus still replaces everything. Not run against a real Canvas, so if Canvas's redirect to file storage fails from the extension, the paste box is the fallback. New dependencies `pypdf`, `python-docx` and `lxml`.
- **Class goal (S5c, Dec 6).** `PUT /api/classes/{key}/goal` and a goal card on the class page: the student picks a letter, the server stores the floor of that letter on the class's own scale, scores the class again against it, and re-plans. Before this a synced class was scored against the default target (90) and no real class had a goal. First named G1 in the branch; renamed because G1 is a milestone in the build plan.
- **Plan and At a glance polish (F11 to F14, Dec 7 to 8).** Long assessment names stay inside the due tiles, week arrows replace the week pills, a week with deadlines and no study blocks still shows them, sessions of one item are numbered, and a past week says it is over. No backend change.
- **Video and member documents (Dec 6 to 8).** The demo video is `docs/video/demo.mp4` (2:24, D4), and every member's `docs/<netid>.md` is on `main` (R12).
- **Confidence (Dec 6).** The confidence score was rebuilt to `docs/confidence-spec.md`: nine signals (grade against target, trend, average, class standing, on time, instructor feedback, early start, consistency, stress) with every weight in `backend/app/engines/confidence_config.json` (versioned, stored on each snapshot), labels at 0.70 and 0.85 (Strong was 0.90 before), early-term shrinkage toward the student's other classes instead of the old floors, a default target of 90 when no goal is set (so a real student now gets a score), snapshots that are append-only (migration `0005`), and a planner whose lead time and study minutes follow the score. Signals with no data are dropped and the rest reweighted: class standing (Canvas gives only the class mean) and stress (no Study Buddy). The seeded demo student's labels changed (STAT, CS and ECON Strong, ENGL On track) because the seeded scores are flat. The top-level weights are the spec's, still pending the lead's written rationale (`docs/confidence-spec.md` section 14).
- **Model.** One model, `gemini-3.8-flash` (since Dec 6, the lead's decision), does both extraction and the planning agent. Before that it was `gemini-3.5-flash-lite`: the stronger `gemini-3.5-flash` had been tried and rejected (too slow, rate-limited), and Run 15 found no accuracy gain from `gemini-3.7-flash` or `gemini-3.8-flash` on announcements. A call takes about 20 seconds, so the call timeout is 120 seconds and a sync reads fewer announcements before its time budget ends (the rest wait for the next sync). The embedding model is `text-embedding-005`, because `gemini-embedding-001` is not available in region `global`.

- **Verifier (A3, Dec 1 to 5).** The first version listed five checks; it now runs the checks in "AI pipeline" above. Added after real-model runs and blind batches: the poster's staff status is recorded but never changes the outcome; "midnight" is not read; a weekday alone that is earlier than the due date asks; "X is now due" for an unknown item asks; one repair pass for badly copied evidence. Every change and its cause is in `eval/RUNS.md`.
- **Evaluation.** The case set grew from about 60 planned to 75, plus 295 blind cases. Unseen-text accuracy is 88.0% against a 90% bar, reported in `docs/evaluation.md`.
- **Pipeline (S1, S2).** `process_sync` reads new announcements oldest first (at most 100 a run), applies a verified change, re-plans through the planning agent and writes the card. A model outage leaves an announcement unread for the next sync; one bad announcement is held and does not stop the others.
- **Canvas details (S7, S8).** Announcements may have no due date on an assessment; courses can be points-based (weights not applied); drop rules (`drop_lowest`, `drop_highest`, `never_drop`) are applied in the grade engine and matched Canvas's own current score to 0.00 points on all five real courses with graded work that the lead checked (`docs/research/canvas-probe-3-prompt.md`; result in `docs/handoff/hriday.md`, S8).
- **Teaching assistants.** Decision (Dec 5): a post from a TA counts like one from the instructor. Not yet applied to the evaluation labels (`eval/CASES.md`).

- **Sync payload (C2, Dec 4).** `POST /api/ingest/sync` gained an optional `submissions[].classMean`
  (in points) and a top-level `calendarEvents[]`, and its validation rules and limits are now fixed
  (`docs/api-contract.md` section 3.2, "C2 additions"). The schema is `backend/app/ingest/schemas.py`;
  the recorded syncs for tests and the replay are `data/synthetic/sync_01` to `sync_09`.
- **Change detection (C4, Dec 4).** `backend/app/ingest/changes.py`: `detect_changes(previous, new)`
  compares two states keyed by Canvas ids; `save_changes(user_id, db, sync_id, changes)` writes the
  `changes` rows with database row ids (`entity_type` is `submission`, `assessment`, `announcement`
  or `course_file`). Rules: `grade_posted` when a score appears or changes (0 counts; `before` keeps
  the old score); `due_moved` when Canvas's due **instant** changes, compared against
  `assessments.canvas_due_at`, so a date Runway applied is never undone; `announcement` for a new id
  or an edited title or body (content hash, `after.reason` is `new` or `edited`); `new_file` for a new
  file id. Missing items are never a change. **First sync:** the previous state is empty, so every
  announcement, graded submission and file is a change, and there is no `due_moved` (announcements
  over 7 days old on a course's first sync are stored `processed`, so the model skips them; C3e). Saving is
  idempotent per sync and writes nothing for an empty list.
- **Ingest (C3, Dec 4).** `POST /api/ingest/sync` is built (`backend/app/routers/ingest.py`,
  storage in `backend/app/ingest/store.py`, pure helpers in `normalize.py`). Decisions: UTC instants
  in the database; `canvas_due_at` versus `due_at` keeps an applied date from being undone; course
  keys from the subject with an abbreviation map; assessment types from the name, then the group,
  re-derived every sync ("Final Project" is a project, not a final; S5b);
  a body over 20 MB is a 400; a queueing failure keeps the data and marks the sync `failed`
  (`docs/api-contract.md` section 3.2, "C3 behaviour").
- **Read APIs (S4a, Dec 5).** `GET /api/home`, `/api/classes`, `/api/classes/{key}`,
  `PUT /api/classes/{key}/confidence` and `GET /api/notifications?tab=` are built
  (`backend/app/routers/read.py`; the response shapes are plain functions in `backend/app/builders/`).
  Grades come from `app.engines.grades`, confidence from the stored snapshots, busyness bands from
  `app.engines.busyness`; nothing calls a model, so a read never fails when the model is down.
  "Today" is the real date unless `RUNWAY_TODAY` pins it (the seeded demo is as of 2026-11-30).
  Contract tests read `frontend/src/data/contract.ts` itself (`backend/tests/ts_contract.py`).
  Plan, glance, versions and sources are S4b (below; `docs/api-contract.md` 3.3, "How the read routes behave").
- **Read APIs, plan and sources (S4b, Dec 5).** `GET /api/plan`, `/api/plan/term`, `/api/plan/glance`,
  `/api/plan/versions` and `/api/sources/{id}` are built in the same router. Week bands and the
  per-day overlap words come from `app.engines.busyness`, prep start dates from the planner's
  `LeadTimePolicy`; nothing is recomputed in the router. `docs/api-contract.md` 3.4 "How the plan
  read routes behave" lists what is empty until calendar events are stored.
- **Plan writes (S4c, Dec 5).** `POST /api/plan/blocks/{id}/done` and `POST /api/plan/versions/{v}/restore`
  (`backend/app/routers/plan.py`). `done` edits the block and the stored plan in place; `restore` saves
  the old plan again as the newest version, so history is never rewritten. (Skip, move, free slots and the glance preview came later, in S4d, below.)
- **Decision cards (S3, Dec 5).** `GET /api/decisions/{id}` and `POST` `undo`, `redo`, `revert-date`
  and `answer` (`backend/app/routers/decisions.py`, rules in `backend/app/pipeline/decisions.py`).
  Undo, redo and revert each save a new plan version that is a copy of an older one; the stale check
  compares the plan's content, not its number, so Undo, Redo, Undo works. The student's `done`
  marks carry over. "Yes" on a question applies a change only when the fact is verified (the
  "ask me first" setting); on an unsure question it records the answer and changes nothing, so a
  card never says something moved that did not. A review found, and we fixed, two cards from
  one announcement sharing a plan, and a date shown on an answered question that had not moved. The
  contract drops `already_undone` (repeated calls return 200) and adds `action_not_available`.
- **Plan edits (S4d, Dec 6).** `POST /api/plan/blocks/{id}/skip` and `/move`, `GET /api/plan/free-slots`
  and `POST /api/plan/glance/preview` (`backend/app/routers/plan_edit.py`, rules in
  `backend/app/engines/planedit.py`, plain code, no model). A skip moves the session to the next free
  slot (another day first) or drops it and lists it as cut; a move is refused with a plain message
  when it breaks a planner rule. They use the assessment's real due date. Known limit: a dropped
  session can come back at the next re-plan.
- **Your data and the real API (B5 and S5, Dec 6).** `GET /api/data/export` (one JSON download of every row
  the student owns, credentials left out) and `POST /api/data/delete` (body exactly
  `{ "confirm": "DELETE" }`; one `DELETE FROM users`, the database cascades to every owned table, including
  shares and notes about the student; the session cookie is cleared). Supporter accounts stay. The frontend
  no longer reads the demo data unless started with `VITE_DEMO=1`.
- **Sharing, supporter and admin (B2, B3, Dec 5 to 6).** Sharing and supporter routes (migration
  `0003`: `shares`, `view_log`, `supporter_notes`) and the nine admin routes. Supporter fields
  outside the shared scopes are absent from the response; admin sees students only as a keyed hash.
- **Canvas survey columns (M4, C3c, Dec 5 to 6).** Migration `0004` and ingest store what the
  extension already sent: `course_staff`, `course_documents`, `external_links`, `date_conflicts` and
  new columns on courses, assessments, assignment groups and announcements. `date_conflicts` is
  filled by nothing yet.
- **Extension (C5, Dec 5).** The Chrome extension pairs, syncs every 30 minutes and checks
  announcements every 15 (S1b), skips courses whose term ended more than 14 days ago, and was run
  against a real Canvas by Arnav. Hosting: a guard stops an older deploy from overwriting a newer
  one (P4, after a deploy-order outage on Dec 6).
