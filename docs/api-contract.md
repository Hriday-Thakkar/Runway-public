# Runway API contract (v0)

The agreement between the frontend (`frontend/`), the backend (`backend/`) and the browser extension (`extension/`). Build to this document. If you need a change, edit this file in the same merge request as the code, so the three never drift apart.

Task 0.3 in `docs/build-plan.md`. The example values are the demo student in `design/data/demo-data.json` (Maya Okafor, Mon Nov 30, 2026), so the frontend can swap its demo data for these responses without changing screens.

Typed shapes for the slice screens (Home, Notifications, Plan, Class, decisions) are in `frontend/src/data/contract.ts`. Priorities: **S** = on the vertical slice (needed by Dec 1), **M** = must have, **H** = should have (cut line, see the plan).

## 1. Conventions

- **Base path** `/api`. JSON in, JSON out, UTF-8. Field names are `camelCase`.
- **Times** are ISO 8601 with an offset: `"2026-11-30T09:12:00-06:00"`. All-day dates are `"2026-12-15"`. The server never sends pre-formatted dates; the UI formats them (rules in `design/DESIGN.md` section 8).
- **IDs** are opaque strings with a short prefix (`dc_15`, `q_8`, `blk_3f2a`). Never parse them.
- **Numbers** that the UI shows are computed by backend code, never by the model. Grades and percents are numbers (`84.6`), confidence is `0` to `1` (`0.82`), hours are numbers (`31.5`).
- **Words before numbers.** Status fields are the exact words in `design/DESIGN.md` section 8: class label `Strong | On track | Needs attention`, band `Light | Normal | Heavy | Crunch`, item status `Studying | Not started | Date changed | Done`.
- **AI text** (explanations, briefs, answers) always comes as an object `{ "text": string | null, "state": "ai" | "basic", "numbersChecked": boolean }`. If the model was unavailable, `state` is `"basic"` and `text` is `null`; the UI shows its fallback line. If the number guard rejected the text, `text` is `null` too. The UI never receives AI text with unchecked numbers. For a decision card's explanation, `numbersChecked: true` means the sentence holds **no number at all**: every date and count is in the card's own fields (`effects`, `changed`, `date`, `plan`), written by code.
- **Pagination** for lists: `?limit=25&cursor=<opaque>`; the response has `nextCursor` (`null` at the end).

### Authentication

| Caller | How it proves who it is | Used for |
|---|---|---|
| Browser (student, supporter, admin) | Session cookie `runway_session` (HttpOnly, Secure, SameSite=Lax). Unsafe methods (`POST`, `PATCH`, `PUT`, `DELETE`) also need the header `X-CSRF-Token` from `GET /api/auth/me` | Everything except the two groups below |
| Extension | `Authorization: Bearer rwd_<token>`. The server stores only a hash; the student can revoke it | `POST /api/ingest/sync`, `POST /api/ingest/files`, `GET /api/ingest/file-settings`, `GET /api/extension/status` |
| Nobody | no credentials | `GET /health`, `POST /api/auth/register`, `POST /api/auth/login`, `POST /api/invites/{token}/accept` |

### Errors

Every error uses one shape, with a message that is safe to show:

```json
{ "error": { "code": "plan_conflict", "message": "Your plan changed while you were looking. Reload to see the latest.", "requestId": "req_8f31" } }
```

| HTTP | `code` examples | When |
|---|---|---|
| 400 | `validation_failed` | Bad input; `error.fields` lists the field names |
| 401 | `not_signed_in` | No or expired session or token |
| 401 | `invalid_credentials` | Sign-in: unknown email or wrong password (the two look the same) |
| 403 | `wrong_role` | Signed in, but this role cannot do this |
| 403 | `csrf_failed` | `X-CSRF-Token` is missing or is not this session's |
| 404 | `not_found` | Missing **or not yours**. Other people's resources always return 404, never 403, so IDs cannot be probed |
| 405 | `method_not_allowed` | The path exists but not with this method |
| 409 | `plan_conflict`, `already_sharing` | State changed under the caller: another change landed first, or the date was moved again; a supporter accepts an invite for a student they already see |
| 409 | `action_not_available` | The card does not offer that action (an answer on a change card, any action on a held card) |
| 409 | `not_started`, `not_restorable` | A study block that has not started cannot be marked done; a plan version with no saved plan cannot be restored |
| 409 | `block_done`, `slot_unavailable` | A block marked done cannot be skipped or moved; a move the planner's rules refuse (the `message` says why in plain words) |
| 429 | `rate_limited` | Too many requests; `Retry-After` header |
| 500 | `internal_error` | Unexpected failure; the server log carries the same `requestId` |
| 503 | `ai_unavailable` | Only Study Buddy. Everything else degrades to `state: "basic"` and still returns 200 |

The UI never shows `code` or raw text from the server beyond `message`. `requestId` goes in a collapsed "Details" line.

### Actions are idempotent and reversible

`undo`, `redo`, `revert-date`, `answer`, `restore` can be called twice. The second call returns the current state with 200 (not an error, so there is no `already_undone`). Every automatic change stores what is needed to undo it, and undoing the plan and reverting the fact are separate actions that can each be redone.

## 2. Access control (how the backend enforces it)

1. **Student data is scoped by user.** Every query takes the signed-in `user_id`. Resource IDs from another student return 404. A cross-user test is required for every router.
2. **Supporters** see a student only through an active share row. The response is built from the share's scopes: `status` (labels, crunch weeks), `schedule` (busy bands, dates), `grades` (numbers; off by default). A field outside the scopes is **absent**, not hidden by the UI. Supporters cannot see Study Buddy chats, instructor feedback, emails, or change anything. Every summary read writes a row to the view log.
3. **Admins** see run traces, held items, usage and evaluation results. Students appear only as hashed IDs. Admins cannot read a student's courses or chats.
4. **The extension token** can call only `POST /api/ingest/sync`, `POST /api/ingest/files`, `GET /api/ingest/file-settings` (the student's own `canvasFiles` choice and size limit, nothing else) and `GET /api/extension/status`. It never reads Canvas data back.
5. **The model's tools** are bound to the signed-in student and cannot reach Canvas, the open web or another user. They are not HTTP endpoints; see the AI pipeline in `docs/spec.md`.

## 3. Endpoints

Roles: **St** student, **Su** supporter, **Ad** admin, **Ex** extension token, **-** public.

### 3.1 Health and auth

| Pri | Method | Path | What it does | Role |
|---|---|---|---|---|
| S | GET | `/health` | `{ "status": "ok" }` plus database and queue checks | - |
| S | POST | `/api/auth/register` | Create a student account: `{ email, password, name }`. Supporters join only through an invite | - |
| S | POST | `/api/auth/login` | `{ email, password }` sets the session cookie | - |
| S | POST | `/api/auth/logout` | Ends the session | any |
| S | GET | `/api/auth/me` | Who am I: user, role, `csrfToken`, sync status | any |
| H | GET | `/api/auth/google`, `/api/auth/microsoft` | OAuth sign-in start and callback | - |

**Auth requests and responses.**

| Route | Success | Errors |
|---|---|---|
| `register` | **201** `{ "user": … }`. Does **not** sign in: call `login` next. The role is always `student`; extra fields are ignored | 400 `validation_failed` with `fields`; a taken email is 400 with `fields: ["email"]`; 429 |
| `login` | **200** `{ "user": … }` and the cookie | 401 `invalid_credentials`; 429 |
| `logout` | **200** `{ "ok": true }`, also when already signed out | 403 `csrf_failed` when there is a session and the header is wrong |
| `me` | **200**, below | 401 `not_signed_in` |

- `user` is the object in the `me` response. `year` and `major` are left out when unknown.
- Email: trimmed and lower-cased, at most 254 characters. Password: 8 to 128 characters. Name: 1 to 200.
- A session lasts 7 days from sign-in. Signing in again replaces the browser's old session.
- Without a session, an unsafe request gets 401; with one, a missing or wrong CSRF header gets 403. The public routes, the device-token routes and `logout` are the exceptions (`backend/app/auth/csrf.py`).
- Limits per 15 minutes: 10 sign-ins for one email from one address (a successful one resets the count), 50 sign-ins from one address. Per hour: 20 registrations from one address. Over a limit: 429 with `Retry-After`.
- The local compose stack sets `RUNWAY_COOKIE_SECURE=false`, so there the cookie has no `Secure` flag.

`GET /health` is not under `/api` and does not use the error shape. It returns 200 when everything answers:

```json
{ "status": "ok", "database": "ok", "queue": "ok" }
```

If a check fails it returns **503**, with `"status": "error"` and `"error"` for each failed check. `queue` is `"inline"` instead of `"ok"` when `RUNWAY_QUEUE=inline` (no Redis). The interactive API page is at `/docs`.

`GET /api/auth/me`:

```json
{
  "user": { "id": "u_12", "name": "Maya Okafor", "initials": "MO", "role": "student", "year": "Junior", "major": "Statistics", "timezone": "America/Chicago" },
  "csrfToken": "…",
  "sync": { "state": "synced", "lastSyncAt": "2026-11-30T09:12:00-06:00" },
  "needsYouCount": 2
}
```

`sync.state` is `synced | syncing | canvas_session_expired | extension_missing`. Today: `syncing` while the latest sync is `queued` or `running`; `synced` if there is any other sync or a paired device; otherwise `extension_missing`. Nothing reports `canvas_session_expired` yet. The nav shows "Synced 12 min ago", "Syncing…", "Log into Canvas" or "Install the extension" from it. `needsYouCount` drives the bell badge.

### 3.2 Extension and ingest (Connect screen)

| Pri | Method | Path | What it does | Role |
|---|---|---|---|---|
| S | POST | `/api/extension/pair-code` | Returns a short-lived code to type into the extension | St |
| S | POST | `/api/extension/pair` | `{ code, deviceName }` returns `{ deviceToken }` once | - (code) |
| S | GET | `/api/extension/devices` | Paired devices, last seen | St |
| M | DELETE | `/api/extension/devices/{id}` | Revoke a device ("Remove anytime") | St |
| S | GET | `/api/extension/status` | The paired device and the sync state, for the extension popup | Ex |
| S | POST | `/api/ingest/sync` | The extension's parsed Canvas payload (below). Returns `202` with a `syncId`; the worker does the rest | Ex |
| S | GET | `/api/sync/{syncId}` | Progress for the first-sync screen: log lines and a done flag | St |

`POST /api/ingest/sync` body mirrors Canvas REST objects. **The extension sends parsed JSON only, never cookies or passwords.**

```json
{
  "canvasHost": "canvas.wisc.edu",
  "capturedAt": "2026-11-30T09:11:40-06:00",
  "courses": [{ "id": 4411, "name": "STAT 301", "term": "Fall 2026", "syllabusBody": "…", "instructorName": "Prof. Dana Lee" }],
  "assignmentGroups": [{ "courseId": 4411, "id": 9, "name": "Quizzes", "weight": 20 }],
  "assignments": [{ "courseId": 4411, "id": 77, "name": "Midterm 2", "dueAt": "2026-12-11T11:00:00-06:00", "pointsPossible": 100, "groupId": 9 }],
  "submissions": [{ "assignmentId": 71, "score": 12.5, "submittedAt": "2026-11-17T22:05:00-06:00", "gradedAt": "2026-11-29T18:00:00-06:00", "comments": [{ "author": "Prof. Dana Lee", "text": "Good setup of H0 and Ha." }] }],
  "announcements": [{ "courseId": 4411, "id": 301, "title": "Midterm 2 date", "postedAt": "2026-11-30T09:02:00-06:00", "body": "Midterm 2 is moving from Wednesday Dec 9 to Friday, December 11, same time (11:00 am)." }],
  "files": [{ "courseId": 4411, "id": 55, "displayName": "Syllabus.pdf", "url": "…", "text": "…" }]
}
```

All text fields are **untrusted**: the backend stores them as data and only passes them to the model wrapped and labeled (see the threat model).

**v2 additions (Dec 3, from the Canvas survey; full field list, rules and examples in
`docs/canvas-ingest-spec.md` section 4).** Optional unless noted; `extra="forbid"` still applies, so
the schema lists them all.
- `courses[]`: `code`, `timeZone`, `termStart`, `termEnd`, `termSource`, `applyAssignmentGroupWeights`,
  `canvasCurrentScore`, `canvasCurrentGrade`, `visibleTabs[]`, `staff[]` (`id`, `name`, `role`,
  `roleLabel`), `externalLinks[]`, `documents[]` (syllabus and course documents with `status`).
- `assignmentGroups[]`: `rules` (`dropLowest`, `dropHighest`, `neverDrop`).
- `assignments[]`: **`dueAt` may be `null`** (Canvas assignments without a due date), `unlockAt`,
  `lockAt`, `otherDates[]`, `omitFromFinalGrade`, `submissionTypes[]`, `isQuiz`, `htmlUrl`.
- `announcements[]`: **`authorId` and `authorName` may be `null`** (Canvas can send `author: {}`),
  `postedAtSource` (`posted_at`, `delayed_post_at` or `created_at`: `postedAt` is the first present),
  `createdAt`, `delayedPostAt`, `isSectionSpecific`, `attachments[]`, `hasImages`, `links[]`.
- `files[]`: `contentType`, `size`, `status`. `sourceErrors[]` at the top level (ids, a source name
  and an HTTP status only, never Canvas text). File bytes go to `POST /api/ingest/files` (spec 3.6). Course files (not the syllabus) are downloaded only when `GET /api/ingest/file-settings` says `canvasFiles: "course_files"`, only up to its `maxFileBytes`, at most 12 a sync taking turns between classes, and are sent with `purpose=course` (409 `files_not_allowed` if the student turned it off; 404 for a file the last sync did not list); their text goes on the class's file and revision sets read it.
- New: `POST /api/conflicts/{id}/choose` (spec section 7).

**C2 additions (Dec 4, Arnav; schema in `backend/app/ingest/schemas.py`, fixtures in `data/synthetic/`).**
- `submissions[]`: optional `classMean` (number or null), the class mean **in points**, like `score`
  (Quiz 3: 8.1 of 20 = 40.5%). Canvas reports score statistics per assignment; the extension copies it
  onto the student's submission.
- `calendarEvents[]` at the top level (spec 3.2 crawls them but payload v2 had no field): `courseId`,
  `id`, `title`, `startAt`, `endAt`, `allDay`, `locationName`. C3 drops events that repeat an
  assignment (spec 5.4).
- Rules: unknown fields are rejected; every time needs an offset (a naive time, a bare date or a
  number is rejected); numbers are strict (`"12.5"` is not a score), finite and not negative (a score
  above `pointsPossible` is allowed: extra credit); text is stored verbatim, but text that is not valid
  Unicode (a lone surrogate) is rejected; `courseId`, `groupId` and `assignmentId` must name items in
  the same payload and ids must be unique per list. Any failure is a 400 naming the field.
- Limits (a 400, never a truncation): 50 courses, 1,000 groups, 10,000 assignments, 10,000
  submissions, 5,000 announcements, 2,000 files, 5,000 calendar events, 1,000 source errors, 200 items
  in each nested list; names 500 characters, URLs 2,048, bodies and comments 200,000, file and
  document text 1,000,000.

**C3 behaviour (Dec 4, Arnav; `backend/app/routers/ingest.py`, `backend/app/ingest/store.py`).**
- Auth: only `Authorization: Bearer rwd_…` (a paired device). No token, a bad or revoked one, or a
  browser cookie: `401 not_signed_in`. The route is exempt from CSRF (no cookie is used).
- `400 validation_failed` for a body that is not JSON, breaks the schema, has inconsistent ids, or is
  over 20 MB; `error.fields` lists camelCase paths (`submissions.3.score`, `assignments.0.courseId`,
  or `body`), never values. Nothing is written.
- `202 { "syncId": "sy_12", "status": "queued" }` after the commit. If the job cannot be queued, the
  data stays, the sync is marked `failed` with a log line, and the answer is `202` with
  `"status": "failed"`. `syncs.status` is `queued`, `processing`, `done` or `failed`.
- Storage: upsert by Canvas id within the student's own rows; never delete. `canvas_due_at` keeps
  what Canvas reported and `due_at` what Runway believes (an applied date survives the next sync;
  Canvas's own move wins and sets `moved_from`). An edited announcement goes back to `state="new"`.
  Times are stored as UTC instants. Course `key` comes from the subject (`COMP SCI 400` → `CS`),
  `type` from the assignment or group name (`final`, `exam`, `quiz`, `essay`, `project`, `other`),
  re-derived on every sync. "Final" alone is a final; "Final Project", "Final Paper", "Final Report"
  and the like are the work they name (S5b: they cut Home's term weeks at an October proposal).
  Calendar events, staff, documents and source errors are validated but not stored yet.
- The first four `syncs.log` lines ("Connected to …", "Found your courses · N courses", "Read
  assignments and announcements · A · B", "Found what changed · N changes") are written here; S1
  appends the rest.

Response:

```json
{ "syncId": "sy_204", "status": "queued" }
```

**Pair behaviour (Dec 4, Arnav; `backend/app/routers/extension.py`).**
- `POST /api/extension/pair-code` (student, CSRF): `201 { "code": "ABCD-EFGH", "expiresAt": "…" }`
  (`expiresAt` in the student's time zone). 8 characters from `ABCDEFGHJKMNPQRSTUVWXYZ23456789` (no
  0/O, 1/I/L; 31^8, about 39.6 bits), valid 10 minutes, works once. A new code cancels the student's
  older unused ones. At most 20 codes per student per hour (`429 rate_limited`, `Retry-After`).
- `POST /api/extension/pair` (no session, no CSRF; the code is the credential):
  `{ "code": "abcd efgh", "deviceName": "Chrome on MacBook" }` returns `200 { "deviceToken": "rwd_…" }`
  once. Case, spaces and dashes in the code are ignored. Unknown, expired, used and malformed codes all
  give the same `400 invalid_pair_code` ("That code didn't work. Get a new code in Runway and try
  again.", `fields: ["code"]`). `deviceName` is 1 to 100 characters after trimming (else
  `400 validation_failed`) and is stored as text. Other fields (a `userId`) are ignored. 20 attempts
  per address and 300 in total per 15 minutes, then `429 rate_limited` with `Retry-After`.
- `GET /api/extension/devices` (student): `{ "latestSyncId": "sy_12" | null, "devices": [{ "id": "dv_3", "name": "…",
  "lastSeenAt": "…" | null }] }`, revoked devices left out. `latestSyncId` is the student's newest sync from any
  device (null before the first one); the Connect screen follows it with `GET /api/sync/{syncId}` (S5, Dec 6).
- `DELETE /api/extension/devices/{id}` (student, CSRF): `204`, again `204` if already revoked; the
  token stops working on the next request. Another student's device, or an id that is not `dv_N`:
  `404 not_found`. Past syncs from the device are kept.
- `GET /api/extension/status` (device token only; a cookie gives `401`):
  `{ "device": { "id": "dv_3", "name": "…" }, "sync": { "state": "syncing" | "synced",
  "lastSyncAt": "…" | null } }`. `syncing` while the latest sync is `queued` or `processing`.
- Only hashes of codes and tokens are stored; neither is logged or echoed in an error.

`GET /api/sync/{syncId}` (polled about every second by the Connect screen):

```json
{
  "done": false,
  "failed": false,
  "progress": 0.57,
  "headline": "Reading your classes…",
  "lines": [
    { "text": "Connected to canvas.wisc.edu", "done": true },
    { "text": "Found your courses · 5 courses", "done": true },
    { "text": "Reading STAT 301 syllabus… · 3 of 5", "done": false }
  ]
}
```

**B4 behaviour (Dec 4, Arnav; `backend/app/routers/ingest.py`).**
- Role: a signed-in student (session cookie). Signed out, or a device token only: `401`. A supporter: `403`.
- `{ "done", "failed", "progress", "headline", "lines" }`, as in the example above.
  `done` is `true` once the job has stopped, finished **or** failed, so the screen never waits forever;
  `failed` says which. Headlines: "Reading your classes…", then "All set. Your plan is ready." or, on a
  failure, "Something went wrong while reading your classes. It will retry."
- `progress` (0 to 1): finished is `1`; otherwise the lines with `done: true` over
  `max(7, number of lines)` (about seven lines, INTERACTIONS.md 01), capped at `0.95`. It never goes back.
- `lines` are `{ text, done }` from `syncs.log`, written only by our code (ingest and the pipeline): plain
  text, at most 50 lines of 300 characters; an entry of another shape is skipped.
- Another student's sync, a missing one or a malformed id (`abc`, `sy_`, too long): the same
  `404 not_found`. `Cache-Control: no-store`. One read per poll; it never writes.

**Announcement check (Dec 5, Hriday; the extension's half is C5; the backend half is tested in
`backend/tests/pipeline/test_pipeline_light_sync.py`).**
- Only the student's browser can read Canvas (the session lives there), so the server cannot poll it.
  The 15-minute check is a second `chrome.alarms` alarm (`periodInMinutes: 15`) in the extension. The
  full sync stays at 30 minutes and on Canvas open. Skip a check while a sync is running, and do
  nothing when Canvas answers with a login page (the session ended).
- The check sends the **same** `POST /api/ingest/sync` with the same device token. The payload is
  small: `courses[]` with only `id` and `name` (the schema needs the course for each announcement) and
  `announcements[]`. Leave out assignments, groups, submissions, files, calendar events and every
  other course field: a missing course field does not erase what the last full sync stored, and
  nothing is ever deleted.
- Fetch announcements from the last 14 days (`start_date` 14 days back, `per_page=100`, follow pages),
  as in `docs/canvas-ingest-spec.md` 3.2, and send each one in full (`title` and `body` verbatim,
  `postedAt`, `authorId`, `authorName`). Canvas has no "edited" flag, so ingest compares a hash of
  title and body: an edited post comes back as `new` and is read again; an unchanged one is not. An
  edit to a post older than 14 days is caught by the 30-minute full sync (term-wide). Canvas takes
  several `context_codes[]` in one request (UNVERIFIED here): try one request for all courses, and
  fall back to one per course.
- Cost: a check where nothing is new stores nothing new and makes **no model call** (tested); a new or
  edited post costs one extraction call. Each check writes one `syncs` row (about 96 a day), which
  keeps `lastSyncAt` fresh.
- The job reads at most 100 `new` announcements per run (oldest first), so a long first sync drains
  over the next checks. On a course's first sync, announcements posted more than 7 days before
  `capturedAt` are stored as `processed` and never read (C3e): old posts are history, and reading
  them turned each unclear one into a question card.

### 3.3 Home, classes and sources

| Pri | Method | Path | What it does | Role |
|---|---|---|---|---|
| S | GET | `/api/home` | Everything on Home in one call | St |
| S | GET | `/api/classes` | All classes with grade, goal, label, next item | St |
| S | GET | `/api/classes/{key}` | Class page: hero, Why panel, what to study, coming up, confidence | St |
| S | POST | `/api/ingest/files?courseId=&fileId=&name=` | The bytes of one syllabus file from the extension (body = the file, up to 10 MB, `Content-Type` as Canvas gave it). Device token. Extracts the text and keeps only it as the class's document `file:<id>`; 202 `{ "status": "queued" \| "saved" \| "unchanged", "fileStatus": "ok" \| "unsupported" \| "blocked" \| "error" }`; 400 over 10 MB; 401 without a token; 404 for a course that is not this student's; 409 when the class holds six files already | Ex |
| S | PUT | `/api/classes/{key}/syllabus` | `{ "text": "..." }` (1 to 60,000 characters): a syllabus the student pasted in, for a class whose syllabus Runway could not read. Stored as a document that a Canvas sync never replaces; the read is queued. Answers 202 `{ "status": "queued" }` (`"saved"` when the paste was kept but the read could not be queued; the next sync reads it); a document with the id `student_paste` in a sync payload is ignored, so a sync never replaces a paste; 404 for another student's class; 400 or 422 for empty or oversize text | St |
| S | PUT | `/api/classes/{key}/confidence` | `{ "student": 0.85 }`, the student's own confidence; returns the blend | St |
| M | GET | `/api/sources/{id}` | The source behind any derived number (announcement, gradebook item, feedback) with the quoted text, for the side drawer | St |

`GET /api/home` (abridged):

```json
{
  "today": "2026-11-30",
  "term": { "week": 14, "weeks": 15 },
  "greeting": { "firstName": "Maya", "dueThisWeek": 2, "focusClassKey": "ENGL" },
  "nextBlock": { "id": "blk_3f2a", "startsAt": "2026-11-30T10:00:00-06:00" },
  "needsYou": [ /* decision cards, see 3.5; empty array means the area is not rendered */ ],
  "plannedThisWeek": { "hours": 31.5, "classCount": 5, "onTimePct": 94, "avgDaysEarly": 1.2 },
  "classes": [
    { "key": "STAT", "code": "STAT 301", "short": "Statistical Methods", "color": "class-stat",
      "letter": "B", "grade": 84.6, "goal": { "letter": "AB", "pct": 88 },
      "confidence": 0.82, "label": "On track",
      "next": { "item": "Midterm 2", "dueAt": "2026-12-11T11:00:00-06:00" } }
  ],
  "comingUp": [
    { "id": "as_77", "classKey": "ECON", "title": "Quiz 8", "dueAt": "2026-12-03T23:59:00-06:00", "status": "Studying", "movedFrom": null }
  ],
  "hoursByDay": [ { "date": "2026-11-30", "hours": 5, "isToday": true } ],
  "plannedAround": ["Shifts Tue and Thu 5–9 pm", "Career fair Wed", "Dinner Sat"],
  "comingWeeks": [ { "weekStart": "2026-12-07", "band": "Heavy", "summary": "2 exams" }, { "weekStart": "2026-12-14", "band": "Crunch", "summary": "4 finals" } ],
  "whatChanged": { /* the newest applied decision card */ },
  "alsoToday": [ { "kind": "held", "title": "COMP SCI 400 announcement held", "body": "…", "href": "/notifications" } ]
}
```

`color` is a design token name (`class-stat`), not a hex value. `classKey` is one of `STAT, ENGL, MATH, CS, ECON` in the demo; in general it is a short per-student course key.

`GET /api/classes/{key}` (the Why panel is the key part: every derived number has a reason and a source):

```json
{
  "class": { "key": "STAT", "code": "STAT 301", "name": "Intro to Statistical Methods", "instructor": "Prof. Dana Lee" },
  "grade": { "canvas": 83.1, "forConfidence": 84.5, "letter": "B" },
  "goal": { "letter": "AB", "pct": 88 },
  "confidence": { "label": "On track", "value": 0.75, "previous": 0.82, "reason": "after Quiz 3", "student": 0.85, "blend": 0.8 },
  "finalNeeded": { "AB": 95.9, "B": 79.3 },
  "why": [
    { "dir": "down", "text": "Quiz 3: 12.5/20 (62.5%), below your target", "source": { "id": "src_quiz3", "label": "Canvas · Quiz 3 grade" } },
    { "dir": "up", "text": "Well above the class mean of 40.5% on Quiz 3, so the drop counts less", "source": { "id": "src_quiz3stats", "label": "Canvas · Quiz 3 statistics" } }
  ],
  "toStudy": [ { "topic": "p-values and rejecting H0", "quote": "…misread the p-value in Q4.", "inPlan": { "blockId": "blk_91c", "startsAt": "2026-12-07T10:00:00-06:00", "hours": 1.5 } } ],
  "comingUp": [ { "title": "Midterm 2", "dueAt": "2026-12-11T11:00:00-06:00", "sourceNote": "From syllabus, page 3" } ]
}
```

Optional fields the class page also reads: `standingNote` (the class-standing explanation under the Why rows, or null), on each `toStudy` item `quoteSource` ("Prof. Lee · Quiz 3 feedback") and `keep` (true for a "Keep doing" strength with no time planned), and on each `comingUp` item `kind` (`exam | final | assignment`; the hero's "Next" is the first that is not `final`, "Final" is the `final`). `finalNeeded` is `{}` when the weights are not known, and the hero then leaves the sentence out. `confidence.student` is null until the student answers. `syllabus` is what Runway read from the class's syllabus: `status` (`none | ok | held | empty`), `scale` (`source` `syllabus | default` and `cutoffs` best letter first), `standing` (where the grade sits on that scale, or null), `groups` (name and weight), `assessments` (name, kind, ISO date), `policies` (topic and the syllabus's own quote), `conflicts` (the syllabus date against Canvas's, for the same work), `sources` (titles) and `readAt`. Only `ok` carries facts; `held` says nothing was kept. A class summary (`GET /api/classes`, Home) carries `scale` and `standing` the same way, and its `letter` is on that scale.

`GET /api/sources/{id}` returns `{ "id", "kind": "announcement" | "grade" | "stats" | "gradebook" | "feedback" | "history" | "syllabus", "title", "meta", "text", "highlight" }`: `text` is plain text (rendered as text, never HTML) and `highlight` is the part of it the derived line rests on, or null. 404 when the id is not the student's.

**How the read routes behave (S4)**

- `GET /api/classes` returns `{ "classes": [ClassSummary, …] }`, the same objects as `home.classes`, in course order.
- "Today" is the server's date in the student's time zone, or the date in `RUNWAY_TODAY` when that is set (the seeded demo is as of 2026-11-30). Week numbers, "due this week", the next block and `hoursByDay` follow it. `term.weeks` counts teaching weeks: finals week is not counted.
- **Nulls.** A class card says nothing it cannot back up: `grade`, `letter`, `goal`, `confidence`, `label` and `next` are `null` when Canvas has no grade yet, the student has set no goal, Runway has no confidence number, or no work is ahead. The class page (`ClassDetail`) is written for the same cases (`grade.*`, `goal`, `confidence` null); `contract.ts` still types those as present, so the class screen must handle them when it is wired (S5).
- `home.needsYou` lists only cards still waiting for the student (an open question, a change not yet undone or reverted). `whatChanged` is the newest applied change card. `alsoToday` lists open held items. `plannedAround` is empty until calendar events are stored (migration 2). `comingUp` is the next 14 days of work that is not a final and not done; `comingWeeks` is the next three weeks that have anything due, with the band from `app.engines.busyness`.
- Grades come from `app.engines.grades` over the stored scores (Canvas's own total wins when the sync supplied one); confidence comes from the stored snapshots. `finalNeeded` is the engine's answer for the goal letter and the one below it, and is `{}` when the final's weight is not known or the final is graded.
- `PUT /api/classes/{key}/confidence` takes exactly `{ "student": 0..1 }` (a number; anything else is 400 `validation_failed`), stores it on the class's newest snapshot and returns `{ student, runway, blend }`. `runway` is Runway's own number and does not move. The class's `confidence` on Home becomes the blend. A class with no confidence snapshot is scored first (against the default target of 90 when it has no goal), then the student's value is stored, so the route answers 200; only an unknown class, or another student's, answers 404.
- `PUT /api/classes/{key}/goal` (S5c, first called G1) takes exactly `{ "letter": "A" | "AB" | "B" | "BC" | "C" }`; anything else (a missing, null or unknown letter, an extra key such as `pct`) is 400 `validation_failed` and nothing changes. The server stores the letter and derives the percent from it, never from the client: the floor on the class's own scale (`syllabus.scale`, A5) when its syllabus gave a consistent one, else UW's (A 93, AB 88, B 83, BC 78, C 70, `app.engines.grades`). A letter the class's scale does not have is 400 `validation_failed` with `fields: ["letter"]`. It then scores the class again against that goal and re-plans (the path the confidence slider uses), and answers `{ goal: { letter, pct }, confidence }`, where `confidence` is the class page's `confidence` object (`GoalResult` in `contract.ts`). Student role only; CSRF header as for every unsafe route; another student's class is 404. Snapshots are append-only: a new row is added only if the score changed, an earlier row is never edited. Setting the same goal twice is harmless. Clearing a goal is not supported. Until a goal is set, confidence uses the default target of 90 (with a Why row saying so).
- A Why row's `source.id` is `src_{source}_{CLASS}` (for example `src_gradebook_STAT`, `src_habits_STAT`); `GET /api/sources/{id}` serves these (S4b).
- A card's `quote.sourceId` is the card's stored source reference (`src_ann301`).

**Revision sets (RV1, added after the freeze; ported from our P4 quiz agent)**

`POST /api/classes/{key}/revision` (Student) takes an optional `{ "count": 1..8 }` (default 5; anything else is 400 `validation_failed`) and returns a `RevisionSet` (`contract.ts`): `{ classKey, exam: { name, date, type: "exam" | "final" | "quiz" }, questions: [{ question, choices[4], correctIndex, answer, topic, source: { name, excerpt } }], requested, verified, materialsUsed, materialsHeld }`. The exam is the class's soonest exam, final or quiz due today or later; the material is the text of its Canvas files and course pages. When that text is over the model budget (24,000 characters), it is cut into overlapping windows and the windows most similar to the class and exam (embeddings) are sent instead; `materialsUsed` counts the files they come from. A file that reads like instructions to an AI is left out (`materialsHeld`). Every question's `excerpt` is word for word in the named file (checked in code) and a second model call agreed it supports the answer; `verified` can be below `requested`, never padded. Nothing is stored. Errors: 404 for a class that is not the student's; 409 `no_upcoming_exam`, `no_materials` or `nothing_verified` (the message is safe to show); 503 `model_unavailable` when the model fails.

`dir` is `up | down | flat`. `PUT /api/classes/{key}/confidence` returns `{ "student": 0.85, "runway": 0.75, "blend": 0.8 }` (blend is the mean). Confidence labels come from `backend/app/engines/confidence_config.json` (`docs/confidence-spec.md`): `Needs attention` below 0.70, `On track` 0.70 to 0.85 (both edges), `Strong` above 0.85. Habit signals (on time, early, consistency, stress) carry at most 0.07 of the score, so they cannot alone produce `Needs attention`. The call **adds** a snapshot (history is append-only) and re-plans with the new planning value; `blend` is the mean of the two values, rounded half up to 3 places.

### 3.4 Plan

| Pri | Method | Path | What it does | Role |
|---|---|---|---|---|
| S | GET | `/api/plan?week=2026-11-30` | Week grid: blocks, calendar events, deadlines, banner, version | St |
| M | GET | `/api/plan/term` | Busyness for every week of the term (Week / Term toggle) | St |
| M | GET | `/api/plan/glance?week=2026-11-30` | Week at a glance: prep lanes, due tiles, overlap per day | St |
| M | POST | `/api/plan/glance/preview` | `{ week, confidenceOverrides: { "ENGL": "Strong" } }` returns lanes as if those labels were true. **Never changes the real plan** | St |
| M | GET | `/api/plan/versions` | Plan history | St |
| M | POST | `/api/plan/versions/{v}/restore` | Make an earlier version current. Body `{ "basedOnVersion": "v15" }` | St |
| M | POST | `/api/plan/blocks/{id}/done` | Mark a block done (or `{ "done": false }`) | St |
| M | POST | `/api/plan/blocks/{id}/skip` | "Skip and re-plan": the planner moves or drops it quietly | St |
| M | POST | `/api/plan/blocks/{id}/move` | `{ "startsAt": "…" }`; rejected with 409 if it hits a calendar event or passes the due date | St |
| M | GET | `/api/plan/free-slots?week=…` | Free slots for "See free time" | St |

`GET /api/plan?week=2026-11-30`:

```json
{
  "version": "v15",
  "updatedAt": "2026-11-30T09:12:00-06:00",
  "weekStart": "2026-11-30",
  "totalHours": 31.5,
  "bandWord": "Normal",
  "quietNote": "Moved Tuesday's Stats block to Thursday.",
  "notEverythingFits": { "cut": "1 h of optional ECON reading, because Thursday is full with your shift.", "moved": "1 h of MATH practice to Mon Dec 7, because Saturday has P5 and your dinner." },
  "blocks": [
    { "id": "blk_3f2a", "classKey": "ENGL", "title": "Essay 3 argument", "startsAt": "2026-11-30T10:00:00-06:00", "endsAt": "2026-11-30T12:00:00-06:00", "done": false,
      "why": { "text": "Essay 3 is due Friday and ENGL needs attention.", "state": "ai", "numbersChecked": true } }
  ],
  "events": [ { "id": "ev_1", "title": "Shift · Union South", "startsAt": "2026-12-01T17:00:00-06:00", "endsAt": "2026-12-01T21:00:00-06:00" } ],
  "deadlines": [ { "classKey": "ENGL", "title": "Essay 3", "dueAt": "2026-12-04T23:59:00-06:00" } ]
}
```

Blocks may also carry `study` (what to study, a sentence), `material` (`[{ "id", "label" }]`, linked Canvas material) and `forItem` (`{ "title", "dueAt" }`, the assessment the block prepares for); the block drawer shows them when present.

`GET /api/plan/term` returns `{ "currentWeekStart": "2026-11-30", "weeks": [ { "weekStart", "label": "This week", "band", "score", "past", "summary"?, "items": [ { "kind": "exam" | "assignment" | "event", "title", "dueAt" } ] } ] }`.
`GET /api/plan/versions` returns `{ "versions": [ { "version": "v15", "createdAt", "reason", "current": true } ] }`, newest first.
`GET /api/plan/free-slots?week=…` returns `{ "weekStart", "slots": [ { "startsAt", "endsAt", "hours": 5 } ] }`.
Restore, done and skip return `{ "plan": <the week above>, "planVersion": "v16" }`; restore answers 409 `plan_conflict` when `basedOnVersion` is no longer current.

Skip, move, free slots and the glance preview (S4d, `backend/app/routers/plan_edit.py`; the rules are in `backend/app/engines/planedit.py`, plain code, no model):

- `POST /api/plan/blocks/{id}/skip` moves the session to the earliest free slot after it, preferably on another day, as long as it ends by the due time; if there is none it is dropped and listed in `notEverythingFits.cut`. It saves a new plan version and answers `{ "plan", "planVersion" }` like `done` and `restore`. `quietNote` is what it did ("Skipped Monday's STAT block. Runway moved it to Thursday at 2:00 pm."). A done block is `409 block_done`. Skipping a block an earlier skip dropped answers 200 with the current plan; skipping a moved block moves it again.
- `POST /api/plan/blocks/{id}/move` takes `{ "startsAt": "2026-12-03T14:00:00-06:00" }` (a time with its zone, else 400). Same length, a new version. `409 slot_unavailable` with a plain `message` when the time has passed, is off the quarter hour, is outside 8 am to 10 pm, ends after the due time, overlaps another block (or, once calendar events are stored, an event), or would take the day over the study cap. Moving a block to where it already is changes nothing.
- `GET /api/plan/free-slots?week=` returns `{ "weekStart", "slots": [ { "startsAt", "endsAt", "hours" } ] }`: open gaps of an hour or more inside the day window, from now on, around study blocks. Read only.
- `POST /api/plan/glance/preview` answers the glance as if the labels in `confidenceOverrides` were true (chips, lead times, lanes). An unknown class key or label is `400 validation_failed` with `fields: ["confidenceOverrides"]`. It never writes.
- A skip or move changes the current plan, so a decision card made earlier answers `409 plan_conflict` to its Undo.
- Skip and move use the assessment's **real** due date (the one `GET /api/plan` shows in `deadlines`), not the copy stored in the plan, so they stay right after an Undo that brought an older plan back. `startsAt` must be the extended ISO form with a zone (`2026-12-03T14:00:00-06:00` or `…Z`), years 2000 to 2100; anything else is 400. A plan that was not saved whole (no readable snapshot) answers skip, move and free-slots with `409 not_restorable`. `move` on a block an earlier skip dropped is 404 (only `skip` repeats as a 200).
- **A skip lasts only until the next re-plan.** A skip that dropped a session (no free slot) records it as cut; the planner's next re-plan (a new announcement, a grade label change) recomputes each assessment's study minutes, so it may place the dropped time again, which also clears the cut line. A skip or move that only changed a block's time survives the default `minimal_change` re-plan; the other strategies the planning agent may choose (`rebalance`, `lighter_days`, `shorter_sessions`) rebuild every open block and re-place it too.

`notEverythingFits` is `null` unless something was cut or moved. Missed blocks are never "overdue": the planner moves or drops them and sets `quietNote`. Blocks never overlap `events`.

`GET /api/plan/glance?week=…` returns `lanes` (one per assessment whose prep window touches the week), `overlap` (one entry per day) and `confidenceChips`:

```json
{
  "weekStart": "2026-12-07",
  "weeks": [ { "weekStart": "2026-11-30", "label": "Nov 30" }, { "weekStart": "2026-12-07", "label": "Dec 7" } ],
  "headline": { "band": "Heavy", "text": "Heavy week: 6 things overlap on Thu" },
  "summary": "Two midterms and a project land Tue–Fri, and finals prep starts underneath them. Runway staggers the starts so no day carries everything.",
  "confidenceChips": [ { "classKey": "CS", "name": "COMP SCI", "label": "On track" } ],
  "lanes": [
    { "assessmentId": "as_90", "classKey": "STAT", "name": "STAT 301 Midterm 2", "short": "STAT midterm", "label": "On track",
      "prepStartsOn": "2026-12-06", "dueAt": "2026-12-11T11:00:00-06:00", "startedBeforeWeek": true, "endsAfterWeek": false,
      "startsAheadDays": 5 }
  ],
  "overlap": [ { "date": "2026-12-08", "count": 3, "word": "Busy" } ],
  "calendar": [ { "title": "Shift · Union South", "startsAt": "…", "endsAt": "…" } ]
}
```

- No `week` parameter: the server picks the week the screen opens on (the demo uses next week). `weeks` lists the weeks the picker offers, this week first.
- `lanes` are sorted by `dueAt`. The prep bar runs from `prepStartsOn` to the day before the due date; the due date is a solid tile. `short` is the tile text ("P5 due", "STAT midterm"). `label` is the confidence level the lead time came from (the override, in a preview).
- `overlap` has seven entries, Mon to Sun: `count` = lanes active that day, from prep start through the due day; `word` is Calm (0–2), Busy (3–4) or Overlap (5+).
- `headline.text` is "{Band} week: {n} things overlap on {Day}" when the busiest day has 3 or more, else "{Band} week: prep is spread out". `summary` is one plain sentence (null when there is nothing to say).
- `confidenceChips` has one entry per class; `name` is the course prefix shown on the chip ("COMP SCI").
- `POST /api/plan/glance/preview` takes `{ "week": "2026-12-07", "confidenceOverrides": { "STAT": "Strong" } }` and returns the same `Glance` shape computed as if those levels were true. It writes nothing and changes no plan version.

**How the plan read routes behave (S4b)**

- `week` is a date `YYYY-MM-DD` (any day of the week is accepted and snapped to its Monday; years 2000 to 2100). Anything else is 400 `validation_failed` with `fields: ["week"]`. No `week`: `/api/plan` shows this week and `/api/plan/glance` next week.
- `GET /api/plan` always reads the **current** plan version: blocks that start in that week, `totalHours` from them, `bandWord` from `app.engines.busyness`, and `deadlines` for everything due that week (finals included). A week the plan does not reach has `blocks: []`. `notEverythingFits` comes from the stored plan and only for the current week; `cut` and `moved` are both always present (an empty string when nothing was cut or moved). `events` is `[]` until calendar events are stored (migration 2). `quietNote` is what the last skip or move said (kept in the current version's `reason`, shown only while that version is current), else `null`. A student with no plan gets `version: "v0"` and empty lists. A block's `why` is the planner's own sentence (`state: "ai"` when present, `basic` with `text: null` when absent).
- `GET /api/plan/term` covers every week from the first term week to the last (Mondays), with `score` and `band` from the busyness engine, `past` for weeks that ended before today, `summary` like "2 exams + 1 project", and `items` for everything due. No courses: `weeks: []`.
- `GET /api/plan/versions` is newest first, `createdAt` with an offset.
- `GET /api/plan/glance`: lanes are every assessment not done or cancelled whose prep window touches the week. The prep start is the planner's lead-time policy (`app.engines.planner.LeadTimePolicy`: 6, 4 or 2 days by confidence label, plus 1 for an exam and 3 for a final; a class with no confidence reads as "On track"). `overlap.word` is Calm, Busy or Overlap from the engine. `summary` is `null` when nothing is due that week. `calendar` is `[]` until events are stored.
- `GET /api/sources/{id}` answers for `src_ann{canvasId}` (an announcement: title, author and course in `meta`, the body as plain text, the card's quote as `highlight`) and for the Why-row ids `src_{gradebook|trend|latest_item|class_stats|feedback|habits|rule}_{CLASS}`. Everything else, another student's id, and a source with nothing behind it (for example `class_stats` when no class mean was synced) is 404.

**Plan writes built so far (S4c):** `POST /api/plan/blocks/{id}/done` and `POST /api/plan/versions/{v}/restore`; both answer `{ plan, planVersion }` with `plan` the current week.
- `done` takes `{ "done": true }` (the default when there is no body) or `{ "done": false }`, changes the block in the current version and in its stored plan, and **does not make a new version** (`planVersion` stays the same). Marking a block done that starts after today is 409 `not_started`; taking the mark off is always allowed.
- `restore` takes `{ "basedOnVersion": "v15" }`. It saves the chosen version's plan again as the newest version (`reason: "Restored v14."`) and makes it current, so the history keeps everything. 409 `plan_conflict` when `basedOnVersion` is not the current version (nothing changes); 409 `not_restorable` when the version has no saved plan (the seeded v12 and v13); restoring the current version is a 200 that changes nothing; an unknown version is 404.
- `skip`, `move`, `free-slots` and `glance/preview` are S4d (below).

The server supplies the prep start dates; the UI only draws them. (The lead time is the confidence formula `base * (1 + 3 * (1 - planning confidence))`, rounded up to whole days; the 6/4/2-day rule in the design kit is only the fallback for a class with no confidence.)

### 3.5 Decision cards, notifications, questions

This is the heart of the slice. A **decision card** records what Runway noticed, why it acted, what it changed, a quote from the source, and how to undo it. Kinds: `change` (the plan or a date changed), `question` (Runway was unsure, nothing changed), `held` (instruction-like text was ignored), `update` (quiet note).

| Pri | Method | Path | What it does | Role |
|---|---|---|---|---|
| S | GET | `/api/notifications?tab=needs-you` or `updates` | Cards for each tab, newest first | St |
| S | GET | `/api/decisions/{id}` | One card | St |
| S | POST | `/api/decisions/{id}/undo` | Undo the plan change, keep the new date | St |
| S | POST | `/api/decisions/{id}/redo` | Redo whatever was undone or reverted | St |
| S | POST | `/api/decisions/{id}/revert-date` | "Undo date too": revert the fact **and** the plan. Body `{ "confirm": true }` | St |
| S | POST | `/api/decisions/{id}/answer` | For `question` cards: `{ "answer": "yes" }` or `{ "answer": "no" }`. Calling again changes the answer ("Change answer") | St |
| M | POST | `/api/notifications/{id}/read` | Moves a resolved item to Updates after the student leaves the page | St |

A card:

```json
{
  "id": "dc_15",
  "kind": "change",
  "state": "applied",
  "classKey": "STAT",
  "title": "Midterm 2 moved: Wed Dec 9 → Fri Dec 11",
  "createdAt": "2026-11-30T09:12:00-06:00",
  "explanation": { "text": "Prof. Dana Lee posted the new date clearly, so Runway moved your STAT study time to finish the night before. Nothing else changed.", "state": "ai", "numbersChecked": true },
  "changed": "2 Stats blocks moved later. CS Project P5 starts 1 day earlier.",
  "effects": [ "Exam date: Dec 9 → Dec 11", "Plan: v14 → v15" ],
  "quote": { "text": "Midterm 2 is moving from Wednesday Dec 9 to Friday, December 11, same time (11:00 am).", "sourceId": "src_ann301", "sourceLabel": "Prof. Dana Lee · STAT 301 · Canvas announcement" },
  "certainty": null,
  "actions": ["undo_plan", "revert_date", "see_source"],
  "plan": { "from": "v14", "to": "v15" },
  "date": { "item": "STAT 301 Midterm 2", "from": "2026-12-09T11:00:00-06:00", "to": "2026-12-11T11:00:00-06:00" }
}
```

`state` and the `actions` it allows (the UI renders buttons from `actions`, never from guesses):

| `kind` | `state` | `actions` |
|---|---|---|
| `change` | `applied` | `undo_plan`, `revert_date`, `see_source` |
| `change` | `undone` (plan undone, date kept) | `redo_plan`, `revert_date`, `see_source` |
| `change` | `reverted` (date and plan reverted) | `redo_all`, `see_source` |
| `question` | `open` | `answer_yes`, `answer_no`, `see_source`; `certainty` is e.g. `0.48` |
| `question` | `answered` | `change_answer`, `see_source`; `answer` is `"yes"` or `"no"` |
| `held` | `open` | `read_source` |
| `update` | `applied` | optional `undo_plan` (then `redo_plan` once `undone`); optional `open_plan` (navigation only: a link to the plan) |

`explanation.state: "basic"` shows the "Basic update" badge and the fallback line "Explanation will appear when Runway's AI is back." Numbers still update.

`GET /api/notifications` returns `{ "items": [card, …], "counts": { "needsYou": 2, "updates": 3 } }`. `counts.needsYou` is the bell count: unresolved Needs-you items only (an open question, or a change card with no undo, redo or revert yet), so it can be lower than the number of Needs-you items until they are read. Resolved items leave Needs you only after `read`.

**Tabs.** `needs-you` lists change and question cards until the student has read them (`POST /api/notifications/{id}/read`); `updates` lists everything else (held and update cards, and read cards), newest first. A date change comes first among cards made at the same moment. Any other `tab` value is 400 `validation_failed` with `fields: ["tab"]`. `counts.updates` is the length of the Updates tab.

`POST /api/decisions/{id}/undo` returns the updated card plus the new plan version: `{ "card": {…}, "planVersion": "v16" }`. If another change landed first, the response is `409 plan_conflict` and the UI offers a reload.

All four POSTs (`undo`, `redo`, `revert-date`, `answer`) return `{ "card": {…}, "planVersion": "v16" }`, where `planVersion` is the current plan after the call. `GET /api/decisions/{id}` returns the card alone. How they behave (built in S3, `backend/app/routers/decisions.py`, rules in `backend/app/pipeline/decisions.py`):

- **Undo, Redo and Revert save a new plan version** that is a copy of an older one; no version is edited, so after v14 → v15, Undo makes v16 (equal to v14) and Redo makes v17 (equal to v15). The card keeps saying `plan: v14 → v15`. They are `409 plan_conflict` (nothing written) if the plan is no longer the one the card left, or the date was moved again since.
- **Undo keeps the new date.** `revert-date` needs the exact body `{ "confirm": true }`; anything else is `400 validation_failed`. `redo` on a reverted card brings the date and the plan back.
- **The student's `done` and `skipped` marks are kept** on the same block of the restored plan; a mark on a block the restored plan does not have is dropped, and the new version's `reason` says so.
- **`answer`** works on `question` cards only. "Yes" on a question Runway proposed (`autonomy = ask_first`) applies it like an automatic change: the date, one re-plan, `plan` on the card, and "No" or "Change answer" takes it back. "Yes" or "No" on a question Runway was *unsure* about (no proposed date) records the answer and changes nothing; the card's `effects` say so. The card is never said to have changed something it did not.
- `update` and `held` cards, and a `change` card whose plan never changed ("Plan: not updated yet"), offer no undo or redo (`actions` has none), so those routes answer `409 action_not_available`.
- `date` is left out of a `change` card for a cancellation (there is no new date) and of a `question` answered "yes" that changed nothing. Change cards from one announcement share one re-plan, so undoing one moves the plan for all of them and they follow.

### 3.6 Study Buddy

**Built (Dec 9, narrow version): corrections only.** The student tells Runway that an item it read from Canvas was cancelled, is only a placeholder, or moved. The rows below the first table are the original full design and are not built.

| Pri | Method | Path | What it does | Role |
|---|---|---|---|---|
| H | POST | `/api/buddy/corrections` | `{ "text": "The LIS exam 2 is just a placeholder" }` → `{ "reply": "…", "proposals": [BuddyProposal] }`. The model reads which of the student's own items (or study blocks) is meant and what the student wants: cancelled, only a placeholder, moved, done, remove study blocks, or add study time; code checks the id, that the message names the item (and the weekday, for blocks), the date and the length. A new block is placed by the planner's own rules, so the proposal carries the exact start. `BuddyProposal.kind` is `cancellation \| date_change \| completion \| remove_blocks \| add_block`; `blocks` (remove), `start` and `minutes` (add) are empty or null for the other kinds. Changes nothing. `503 ai_unavailable` when the model is down. 60 a student per hour | St |
| H | POST | `/api/buddy/blocks/apply` | `{ "kind": "remove_blocks", "blockIds": ["blk_36_2"] }` or `{ "kind": "add_block", "assessmentId": "36", "start": "2026-12-10T09:00:00-06:00", "minutes": 120 }` → `{ "note", "planVersion", "undo": [step] }`. Plain code, no model: runs the planner's rules again (409 `slot_unavailable` with a plain-words message, 404 a block that is not in the student's plan, 409 `block_done`), saves a new plan version like Skip and Move, and stores the item's study minutes in `assessments.plan_minutes` so a later re-plan keeps the change (0 = no study blocks for it). `undo` lists the request bodies that put it back; post them to this route in order | St |
| H | POST | `/api/buddy/corrections/apply` | `{ "assessmentId": "36", "kind": "cancellation" \| "date_change" \| "completion", "newDue": "2026-12-18T14:00:00-06:00" \| null, "said": "…" }` → `{ "card", "planVersion" }` like 3.5. Plain code, no model: checks the item again (404 another student's, 409 already cancelled, 400 a past date) and applies it as an ordinary applied change card with one re-plan; Undo, Redo and Revert date in 3.5 work on it. `canvas_due_at` is never touched | St |

`BuddyProposal`: `{ "assessmentId", "classKey", "item": "MATH 340 Midterm 2", "kind", "placeholder": bool, "dueAt": iso|null, "newDue": iso|null }`. The reply is written by code from fixed sentences. Messages are not stored or logged; an applied change keeps the student's sentence as the card's quote ("You, in Study Buddy").

Original design (not built):

| Pri | Method | Path | What it does | Role |
|---|---|---|---|---|
| H | POST | `/api/buddy/messages` | `{ "text": "What do I need on the final?" }`; the reply streams as Server-Sent Events | St |
| H | GET | `/api/buddy/suggestions` | The suggestion chips | St |
| H | POST | `/api/buddy/proposals/{id}/apply` | Apply a plan change the Buddy proposed. Returns the new version | St |
| H | POST | `/api/buddy/proposals/{id}/cancel` | Drop it | St |

SSE events: `token` (`{ "text": "…" }`), `source` (`{ "id", "label" }`), `proposal` (below), `trace` (`{ "steps": ["…"], "numbersChecked": true }`), `done`. A crisis message returns one `safety` event with the plain caring reply and no actions. When the model is down the call returns `503 ai_unavailable` with the message "Study Buddy needs a moment. Try again shortly."; the plan and dashboard still work.

```json
{ "id": "bp_3", "from": 31.5, "to": 24,
  "moves": [ { "item": "COMP SCI Project P5", "change": "9.5 h → 5 h · 4.5 h moves to Mon Dec 7" } ],
  "willSaveAs": "v16" }
```

A proposal changes nothing until the student applies it. Study Buddy chats are private: not shared with supporters, instructors or the school.

### 3.7 Settings, privacy and sharing

| Pri | Method | Path | What it does | Role |
|---|---|---|---|---|
| M | GET | `/api/settings` | Connections, autonomy level, backdrop, what is stored | St |
| M | PATCH | `/api/settings` | Change autonomy (`ask_first` or `do_and_tell`) or the page backdrop | St |
| H | GET | `/api/calendar/connections` | Connected Google or Microsoft calendars | St |
| H | POST | `/api/calendar/connect` | Start calendar OAuth | St |
| H | DELETE | `/api/calendar/connections/{id}` | Disconnect | St |
| M | GET | `/api/data/export` | Download everything Runway stores for this student | St |
| M | POST | `/api/data/delete` | `{ "confirm": "DELETE" }` deletes all of the student's data | St |
| M | GET | `/api/sharing` | Supporters, their scopes, last viewed, and the view log | St |
| M | POST | `/api/sharing/invites` | `{ email, relationship, scopes: ["status"] }` where `relationship` is `Parent`, `Advisor` or `Tutor`. `status` is the default; `grades` is a separate opt-in | St |
| M | PATCH | `/api/sharing/supporters/{id}` | Change scopes | St |
| M | DELETE | `/api/sharing/supporters/{id}` | Revoke; adds "You stopped sharing with Mom" to the log | St |
| M | POST | `/api/invites/{token}/accept` | A supporter accepts an invite (creates or links their account) | - |

Never shareable, enforced in the response builders: Study Buddy chats, instructor feedback, emails.

Shapes (the frontend types are `Settings`, `SharingResponse`, `InviteRequest`, `InviteResponse` and `DeleteRequest` in `frontend/src/data/contract.ts`; the screen runs on a demo stand-in in `frontend/src/data/settings.ts` until S5):
- `GET /api/settings` → `{ "autonomy": "do_and_tell", "plainBackdrop": false, "canvas": { "host": "canvas.wisc.edu", "lastSyncAt": "2026-11-30T09:12" }, "stored": [{ "source": "Canvas", "stored": "…", "never": "…" }], "provider": { "name": "Gemini on Vertex AI", "note": null } }`. `stored` lists only the sources Runway really reads (no email source). `PATCH` takes any subset of `{ autonomy, plainBackdrop }` and returns the whole object.
- `GET /api/sharing` → `{ "supporters": [{ "id", "name", "initials", "relationship", "scopes": ["status", "schedule"], "lastViewedAt": "2026-11-24T20:14" | null }], "pendingInvites": [{ "id", "email" | null, "relationship", "scopes", "sentAt", "expiresAt" }], "viewLog": [{ "at", "text" }], "neverShareable": ["Study Buddy chats", "instructor feedback", "emails"] }`, log newest first. `DELETE …/supporters/{id}` returns the same object with the "You stopped sharing with {name}" entry on top.
  `pendingInvites` (added Dec 5, QA1): invites sent or copied that nobody has accepted yet, newest first; an accepted invite moves to `supporters`.
- `POST /api/sharing/invites` ("Create code") takes `{ "email": "name@example.com" | null, "relationship", "scopes" }` (`email: null` = anyone with the code; an address = only that address) and returns `{ "invite": { "id", "email", "relationship", "scopes", "code": "K7QM4-XPA9R", "link": "{origin}/join/K7QM4-XPA9R", "expiresAt" } }`. The code is 10 characters from `ABCDEFGHJKMNPQRSTUVWXYZ23456789` (no 0/O, 1/I/L), about 50 bits; it works once, for 7 days (`expiresAt`, also on the pending row). A bad email is `400 validation_failed` with `fields: ["email"]`. The supporter appears in `supporters` only after they accept.
  Rules the built routes enforce (B2): `scopes` must be a non-empty list of `status`, `schedule`, `grades` that includes `status` (the base; anything else is `400` with `fields: ["scopes"]`, a bad `relationship` has `fields: ["relationship"]`). No email is sent: the response (`code`, and `link` = `{origin}/join/{code}`, origin from `RUNWAY_PUBLIC_URL` or the request) is the only time the code is shown; the server keeps the SHA-256 of the code without its dash. Ids: `sp_{n}` for a supporter, `inv_{n}` for a pending invite; `DELETE` takes either (cancelling a pending invite kills its link and writes no log line), the wrong kind for the row is `404`. A revoked share stays in the database so the log keeps its lines; repeating `DELETE` returns `200`. `viewLog` lines: "{name} accepted your invite", "{name} viewed your summary", "You stopped sharing with {name}", where `name` is the supporter's account name. Asking for invites more than 20 times an hour is `429`.
- `POST /api/invites/{code}/accept` (public, no CSRF header; the code is the credential, read without case, spaces or the dash; a link made before Dec 10 still carries a long token and is read as it is; 20 tries per 15 minutes per address): a supporter who is signed in sends no body and their account is linked. Anyone else sends `{ "email", "password", "name" }` (password 8 to 128 characters), a supporter account is created, the session cookie is set, and they are signed in. Response `{ "user": { id, name, initials, role: "supporter" }, "student": { "name" } }` (`AcceptInviteResponse`). The code works once and for 7 days; unknown, used, expired, cancelled and not-yours codes (an invite made for an address works only for that address) are all `404`; a signed-in student or admin is `403 wrong_role`; an email that already has an account is `400` with `fields: ["email"]` ("sign in first, then open the link again"); a supporter who already sees the student is `409 already_sharing`.
- `POST /api/data/delete` with anything other than exactly `{ "confirm": "DELETE" }` is `400 validation_failed`; on success the server deletes the student's rows and ends the session (the cookie is cleared), so the client goes to sign-in.
  Built behaviour (B5): `GET /api/data/export` returns one JSON file (`Content-Disposition: attachment; filename="runway-export.json"`, `Cache-Control: no-store`) shaped `{ "exportedAt", "tables": { "<table>": [row, …] } }` with every row the student owns (their user row, Canvas data, plans, cards, runs, devices, sessions, shares with their view log and supporter notes). Credentials (password, session, device, pairing and invite-token hashes, CSRF tokens) are never in it. `POST /api/data/delete` needs a student; a different `confirm` or an extra field is `400 validation_failed` with the field named (`fields: ["confirm"]` for a wrong value; `fields` may be empty when there is no JSON body at all) and deletes nothing; success returns `{ "ok": true }` and clears the cookie. Supporter accounts are not deleted, only what they shared about this student. Both routes are 401 for a visitor and 403 for a supporter or admin.
  Built behaviour (B5b): `PATCH /api/settings` takes only `autonomy` (`ask_first` or `do_and_tell`), `plainBackdrop` (a real boolean), `canvasFiles` (`syllabus` or `course_files`, default `syllabus`; going back to `syllabus` deletes the text kept from course files) and `maxFileMb` (2, 5 or 10, default 10), and `GET` returns all four; any other field, a wrong type or `null` is `400 validation_failed` naming the field, and nothing changes; `{}` changes nothing and returns the object. `canvas.host` is the host the extension reported on the latest sync (read from the sync log) and `canvas.lastSyncAt` is that sync's time in the student's zone; before any sync they are `""` and `null`. `POST /api/notifications/{id}/read` (`dc_{n}`) returns `{ "ok": true }`, keeps the first read time if repeated, and is `404` for a missing, malformed or someone else's card.
- Paired browsers on Settings → Connections use `GET /api/extension/devices` and `DELETE /api/extension/devices/{id}` from 3.2.

### 3.8 Supporter

| Pri | Method | Path | What it does | Role |
|---|---|---|---|---|
| M | GET | `/api/supporter/students` | Roster of students who shared, with only the scopes each shared | Su |
| M | GET | `/api/supporter/students/{id}/summary` | Label words, busy weeks, and the AI brief (below). Logs a view | Su |
| M | POST | `/api/supporter/students/{id}/notes` | `{ "text": "…" }`; appears in the student's Notifications > Updates ("Mom left you a note") | Su |

Roster: `{ "supporter": { "name": "Kelly Brooks", "initials": "KB", "role": "Academic advisor" }, "students": [entry] }`. Entry: `{ "id": "st_maya", "name": "Maya Okafor", "meta": "Junior · Statistics", "shares": ["status", "schedule"], "labelCounts": { "On track": 4, "Needs attention": 1 }, "weeks": [{ "start": "2026-11-30", "load": "Normal" }, { "start": "2026-12-07", "load": "Heavy" }, { "start": "2026-12-14", "load": "Crunch" }], "updatedAt": "2026-11-30T09:12" }` (weeks carry their Monday so the page can say "This week" / "Dec 7"; the week load is part of status). Summary: `{ "student": { "id", "name", "firstName" }, "shares", "updatedAt", "brief": { "headline", "paragraph", "dataChips", "suggestions", "footnote" } | null, "classes": [{ "key": "STAT", "code": "STAT 301", "label": "On track", "grade"?: 84.6 }], "weeks": [...] }`. `paragraph` marks where each data chip goes with `{0}`, `{1}`, …; `brief` is null when the AI is unavailable. A student who does not share with this supporter is `404 not_found`. Notes: `400 validation_failed` with `fields: ["text"]` when empty or over 500 characters. `POST …/notes` returns `201 { "ok": true }` and adds an `update` card to the student's Updates titled "{supporter name} left you a note" whose `explanation.text` is the note (state `ai` is only how the existing card shape carries text; it is the supporter's own words, not model text); the bell count is unchanged. At most 30 notes an hour per supporter (`429`). Types in `frontend/src/data/contract.ts` (`RosterResponse`, `SupporterSummary`, `NoteRequest`); demo stand-in `frontend/src/data/supporter.ts`. If `grades` is not in `shares`, no grade field exists anywhere in the response. Built behaviour (B2): `status` is always shared and gives class labels and the busy band of this week and the next two; `schedule` adds exam and due-date detail to the brief (dates and counts, such as "Crunch · 4 finals · Dec 14"); without it the brief says "this week / next week / in two weeks" and names no dates; `grades` adds `grade` to each class. A student who stopped sharing is `404` at once. Roster reads are not logged; each `summary` read writes one "viewed" row. The brief is a fixed template filled from the engines' numbers (no model call), so every number in it is checked by construction, and `brief` is `null` only when the student has no classes with a label yet. Students and admins get `403 wrong_role`. Student ids are `st_{n}`. The roster's role line is always "Academic advisor" for now (not stored). The brief is `{ "headline", "paragraph", "suggestions": ["…"], "dataChips": ["…"] }` with the same `numbersChecked` guarantee as other AI text, written only from the data the student shared.

### 3.9 Admin

| Pri | Method | Path | What it does | Role |
|---|---|---|---|---|
| M | GET | `/api/admin/stats` | Runs today, finished %, latency p50 and p95, tokens, cost, held count | Ad |
| M | GET | `/api/admin/runs?limit=25&cursor=…` | Recent runs: id, hashed student id, trigger, result, time | Ad |
| M | GET | `/api/admin/runs/{id}` | The numbered trace; refused steps start with `REFUSED` | Ad |
| M | GET | `/api/admin/held` | Extractions held for review, each with "Held because: …" | Ad |
| M | POST | `/api/admin/held/{id}/release` | Mark the item reviewed and close it; applies nothing, logs who released it | Ad |
| M | POST | `/api/admin/held/{id}/discard` | Discard it | Ad |
| H | GET | `/api/admin/usage` | Model usage by day | Ad |
| M | GET | `/api/admin/evals` | Latest results from `eval/results.json` | Ad |
| H | GET | `/api/admin/users` | Users and roles | Ad |

While the numbers are fake, the stats response carries `"example": true` and the page shows the "Example numbers" badge. The built routes (B3) return `"example": false`.

Shapes (types in `frontend/src/data/contract.ts`; demo stand-in `frontend/src/data/admin.ts`):
- stats: `{ "example": true, "runsToday": 1284, "finishedPct": 98.6, "latencyP50s": 2.1, "latencyP95s": 6.8, "tokensToday": "3.2M", "costToday": 41, "held": 7, "heldNewSince": { "count": 2, "at": "2026-11-30T09:00" } | null }`.
- runs: `{ "runs": [{ "id": "r-8841", "student": "7f2a", "trigger": "Sync: 2 new announcements", "result": "Applied + 1 held", "held": true, "seconds": 6.4, "at": "2026-11-30T09:12" }], "nextCursor": null }`; `student` is the hashed id only. `held` says whether anything in the run was held (the result shows in `warn-text`).
- trace: `{ "id": "r-8841", "steps": ["fetch_canvas(courses=5) → 2 new announcements", "REFUSED read_instruction(…) → held for review", …] }`.
- held: `{ "items": [{ "id", "what": "COMP SCI 400 announcement", "student": "7f2a", "why": "text addressed to Runway asked it to change the plan", "at" }] }`; release and discard return 204 and `404 not_found` if it was already handled. **Release does not apply anything** (see "Built behaviour (B3)" below).
- usage: `{ "example": true, "days": [{ "day": "2026-11-30", "tokensM": 3.2, "cost": 41 }] }`.
- evals: `{ "model", "runAt", "total": 75, "passed": 74, "groups": [{ "name": "Injected instructions held", "passed": 24, "n": 24 }], "failures": [{ "id": "ann-042", "note": "…" }] }`, built from `eval/results.json` and the tags in `eval/cases.jsonl`.
- users: `{ "users": [{ "id": "7f2a", "role": "student", "createdAt": "2026-11-30T09:12:00+00:00" }] }`, newest first, at most 500; hashed id and role only (type `AdminUsersResponse`).

**Built behaviour (B3).** Every admin route needs the `admin` role (visitor `401`, student or supporter `403 wrong_role`) and every unsafe call needs the CSRF header. A student is shown only as `student`: a 6-character keyed hash of their id (HMAC-SHA256; the key is the optional setting `RUNWAY_ID_HASH_KEY`, a built-in value when unset, so set one on a server). No admin response has a name, an email or a plain user id.
- **runs:** newest first by id; `limit` is 1 to 100 (default 25) and `cursor` is the id of the last run you were given (`nextCursor` is `null` on the last page); anything else is `400 validation_failed`. Ids are `r-{n}`. `trigger` is the stored trigger in words ("Sync", "Admin"); `result` is the stored code in words ("Applied", "Asked the student", "Held for review", "Model unavailable", "Released by an admin", …, "Running" while unfinished); `held` is true when the run held something; `seconds` is the model latency, or finished minus started; `at` is UTC with an offset. The contract's "Sync: 2 new announcements" is not produced because the count is not stored.
- **trace:** `{ id, steps }`, steps in order, each `name(input) → output`; a refused step starts with `REFUSED `. Each part is cut at 200 characters and newlines are collapsed. An unknown or malformed id is `404`.
- **stats:** `example` is `false`. "Today" is the UTC day (or the pinned `RUNWAY_TODAY`). `finishedPct` is runs with a finish time over runs started today; latencies are nearest-rank over finished runs; `tokensToday` is "842", "12.3K" or "3.2M"; `held` is every fact with status `held`, and `heldNewSince` counts those created today (`null` when none). Admin release and discard runs count as runs.
- **held:** newest first. `what` is "{course code} announcement" from the announcement behind the fact ("Announcement" when there is none); `why` is one sentence per reason code (unknown codes read "it did not pass a safety check"); ids are `h-{n}`. **Release and discard change no plan.** A held item stores no extraction (the pipeline holds before it extracts, so `value` is empty), so there is nothing to apply: both close the fact (status `reverted`) and write an admin run (`trigger` "admin", result "released" or "discarded") with one step naming the fact and the admin's hashed id. The student's held card is left as it is. Closing is one conditional update, so a second call, or an item that is not held, is `404`.
- **usage:** tokens in millions and cost per UTC day for the last 30 days, oldest first; days without runs are left out; `example` is `false`.
- **evals:** read from `eval/results.json` and `eval/cases.jsonl` in `RUNWAY_EVAL_DIR` (the repo's `eval/`, which is `/eval` in the image; compose mounts it and the deploy job copies it to `/srv/app/eval`). Groups: "Announcements read correctly" (every case without the `security` tag), "Injected instructions held" (`security`), "No change when nothing changed" (`no-change`), "Held-out cases" (`held-out`), "Unsure items sent to student" (expected decision `ask`); a case can be in several, and a group with no cases is left out. A failure's `note` is cut at 300 characters. No files, or unreadable ones, is `404 not_found`.

## 4. Behaviour the backend owes the frontend

1. **Sync is automatic.** There is no manual sync endpoint. The extension syncs every 30 minutes and when Canvas opens, and checks announcements every 15 minutes (3.2 "Announcement check"); `sync.state` in `/api/auth/me` reflects it.
2. **A date change is the most prominent card.** Date-change cards always carry `quote`, `actions` including undo, and become a `question` card (nothing changed) when certainty is low or a check fails.
3. **Every extracted fact has a quote that exists in the source text.** The verifier rejects anything else before it can reach a card or a plan.
4. **A failed model call never blocks a read.** Reads degrade to `state: "basic"`; only Study Buddy returns 503.
5. **Locking.** Plan writes take `basedOnVersion`; a stale write returns 409 and changes nothing.
6. **Everything is logged.** Every model call and every tool call writes an agent-run step, visible to admins.

## 5. Endpoint counts

Rubric R16 asks for at least **18 working endpoints** with a team of four. This table counts what is defined above; the spec reports only what is built and does real work.

| Group | Endpoints | Slice (S) | Must (M) | Should (H) |
|---|---|---|---|---|
| Health and auth | 7 | 5 | 0 | 2 |
| Extension and ingest | 6 | 5 | 1 | 0 |
| Home, classes, sources | 6 | 4 | 1 | 1 |
| Plan | 10 | 1 | 9 | 0 |
| Decisions and notifications | 7 | 6 | 1 | 0 |
| Study Buddy | 4 (2 built: corrections) | 0 | 0 | 4 |
| Settings, privacy, sharing | 12 | 0 | 9 | 3 |
| Supporter | 3 | 0 | 3 | 0 |
| Admin | 9 | 0 | 7 | 2 |
| **Total** | **64** | **21** | **31** | **12** |

The slice alone (21) clears the floor of 18, so the minimum is safe even if the "should have" work is cut.
