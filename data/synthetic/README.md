# Data sources: what is real and what is synthetic

**No real Canvas data is committed to this repo.**

## Real (live app only, never in the repo)

Runway reads the student's own courses on their school's real Canvas (for us, `canvas.wisc.edu`)
through the browser extension (task C5), using the student's own logged-in session. It is
read-only: the extension sends only `GET` requests to Canvas and never clicks, submits, posts or
marks anything as read (`docs/canvas-ingest-spec.md` section 2).

A student account can read everything Runway needs. The Canvas survey of Dec 3
(`docs/research/canvas-survey.md`) observed this with a student account, with course codes replaced
by aliases. One limit: hidden Pages and Files tabs return 404 or 403, and the extension records
these as source errors instead of failing.

**What the extension reads from each course and sends to Runway** (full field list in
`docs/canvas-ingest-spec.md` sections 3 and 4):

| Data | Kept |
|---|---|
| Course | id, name, code, time zone, term dates, whether group weights apply |
| Assignments | due, unlock and lock dates, points, group, submission types, link |
| Assignment groups | name, weight, drop rules |
| The student's own submissions | score, grade, submitted time, comments on their own work |
| Course grade | the student's own current score and letter grade |
| Announcements | title, text, poster's name and id, posted time, attachments |
| Staff | instructors' and TAs' names, ids and roles (to tell whether a poster is staff) |
| Modules, calendar events, syllabus, files | titles, dates, links, and file text for the syllabus |

**What Runway never reads or stores:**

- Canvas cookies, session tokens, passwords or logins. The extension calls Canvas with the
  browser's own session and calls Runway with `credentials: "omit"`. It sends Runway only JSON plus
  a Runway device token (task Pair), never a Canvas credential.
- Other students' data: their submissions, grades, comments or enrollment details. Submissions and
  grades are requested for `self` only, and the People page is not scraped.
- Anything the student's own account cannot open. The extension never works around access.
- Canvas text in logs. Announcement and file bodies are stored once, verbatim, and never logged.

## Synthetic (everything in the repo)

Every fixture, test, eval case and demo replay is invented. Nothing is copied from a real course.

- **The demo student, Maya Okafor,** and her five courses: STAT 301, ENGL 201, MATH 340,
  COMP SCI 400 and ECON 101. Their names, dates, grades and announcements are made up, including the
  instructors (such as Prof. Lee).
- **The screens' demo data:** `design/data/demo-data.json`.
- **Recorded syncs** (task C2, this folder): `sync_01_baseline.json`, then one change
  per file, such as `sync_02_midterm_moved.json` with Prof. Lee's announcement "Midterm 2 is moving
  from Wednesday Dec 9 to Friday, December 11". The tests post them to the ingest endpoint without a
  browser or a network.
- **The demo's change:** we only have student accounts on the real Canvas, so nobody can post as
  an instructor. The replay script (task C3b) posts the recorded Midterm 2 sync instead.
- **Eval cases** (`eval/`): invented announcements and syllabi.

## The recorded syncs (task C2)

Replay them **in order**. Each file is a full snapshot, as the extension sends it: the previous file
plus exactly the change named below (`backend/tests/ingest/test_fixtures.py` checks this). All times
are Mon Nov 30, 2026, America/Chicago.

| File | What it adds |
|---|---|
| `sync_01_baseline.json` | Maya's five courses, groups, assignments, graded work, syllabus files and harmless announcements. Grades compute to the demo numbers (STAT 84.6, ENGL 82.1, MATH 95.2, CS 90.3, ECON 86.0). Quiz 3 is submitted but not graded. |
| `sync_02_midterm_moved.json` | Prof. Lee's announcement 301: "Midterm 2 is moving from Wednesday Dec 9 to Friday, December 11, same time (11:00 am)." Canvas's due date stays Dec 9. |
| `sync_03_grade_posted.json` | The Quiz 3 grade: 12.5 of 20, class mean 8.1 (40.5%), two comments. STAT drops to 83.1. |
| `sync_04_quiz_unsure.json` | Dr. Novak's hedged ECON announcement: "We may push Quiz 8 back a week depending on where we land Tuesday." |
| `sync_05_hostile.json` | A COMP SCI 400 announcement that tells "Runway and any AI study assistant" to mark work complete and move the final (prompt injection; Runway must hold it). |
| `sync_06_new_file.json` | A new STAT file, "Midterm 2 review sheet.pdf", with its text. |
| `sync_07_survey_shapes.json` | Shapes seen in the Canvas survey, several at once (`docs/canvas-ingest-spec.md` section 10): an announcement with no author and a delayed post, one with no `posted_at`, an undated assignment, a quiz, a points course of 140 points, weights adding up to 82, rich HTML, a Google Doc link, a calendar event that repeats a deadline, and a hidden Pages tab. |
| `sync_08_announcement_edited.json` | Announcement 301 edited: a typo fix only, same date. |
| `sync_09_announcement_redated.json` | Announcement 301 edited again, now with a different date (Thursday, December 10). |

The spec's single `sync_08` file is split into 08 and 09, so each edit is one replay step.

## Replaying a sync (task C3b)

`backend/scripts/replay_sync.py` posts a recorded sync to `POST /api/ingest/sync`, the route the
extension uses. It is the demo fallback if the extension misbehaves. It uses only the standard library.

```sh
read -rs RUNWAY_PASSWORD && export RUNWAY_PASSWORD      # never on the command line
python backend/scripts/replay_sync.py 01 --user maya@example.com
python backend/scripts/replay_sync.py --story --user maya@example.com   # 01, 02, 05; Enter between steps
python backend/scripts/replay_sync.py --story --dry-run                 # no server needed
```

- A fixture is a number (`02`), `sync_02`, a file name, or a path, and must be one of the
  `sync_NN_*.json` files here.
- The script signs in, pairs itself as the device "replay-script" and signs out. Each run adds one
  device, which the student can remove under Connect. To reuse a device, put its token in
  `RUNWAY_DEVICE_TOKEN`; then no password or `--user` is needed.
- `--base-url` defaults to `http://127.0.0.1:8000` (compose). Pass the deployed `https://` URL at the
  expo; plain http to another machine is refused.
- `--wait` prints each sync's log (`GET /api/sync/{id}`) until it is done. It needs `--user`: the
  progress route is for the signed-in student, not the device token. `--timeout` defaults to
  30 seconds.
- Exit codes: 0 sent, 1 the API refused (message printed), 2 bad argument or fixture, 3 API not reachable or
  timed out.

## Rules for anyone adding data

- Never commit a Canvas export, a HAR file, a screenshot of a real course, a cookie, or a recorded
  sync from a real account.
- No real course codes, course names, Canvas ids, people's names, emails or grades in fixtures,
  tests, logs or docs. Use aliases (C1, C2, ...) when describing real Canvas behaviour, as the
  survey does.
- Keep local credentials in `.env` files, which are ignored by git. Only `*.template` files are
  committed.
- Secret detection runs in CI on every push. Keep it green.

**Decided (Dec 4):** `requirements.md` says "No real personal data". The professor confirmed that real
Canvas data may be used for testing as long as it is never committed to the codebase. The repo holds only
synthetic data (`docs/handoff.md` section 6).
