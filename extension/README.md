# Runway Chrome extension (C5)

Reads the student's own Canvas through their logged-in browser session, **read-only**, and sends
the parsed classes, assignments, grades and announcements to Runway as JSON. Spec:
`docs/canvas-ingest-spec.md` (sections 2 to 4); payload: `docs/api-contract.md` section 3.2;
pairing: contract 3.2 "Pair behaviour".

## Load it in Chrome (about 2 minutes)

1. Build it: `cd extension && npm ci && npm run build`. This writes `extension/dist/`.
2. Open `chrome://extensions`, switch on **Developer mode** (top right), click **Load unpacked** and
   choose the `extension/dist` folder (not `extension/`).
3. Start Runway (`docker compose up`, see the root `README.md`) and sign in at
   http://localhost:5173. On **Connect** (`/connect`), click **Get a pairing code**.
4. Click the Runway icon in Chrome's toolbar (pin it from the puzzle-piece menu). Type the code.
   Under **Addresses**, check the Runway address (`http://localhost:5173` by default) and your Canvas
   address (`canvas.wisc.edu` by default). Click **Pair**.
5. Chrome asks to let Runway read and change data on your Canvas site (and on the Runway site, when that is an https address): allow
   it. (Chrome's wording says "change", but the extension only ever sends GET requests to Canvas;
   a unit test fails on anything else.) Chrome may close the popup while it asks; that is fine:
   with a local Runway the browser is already paired, and allowing the site starts the first sync.
   If you dismissed the prompt, the popup says **Allow access**; click it to be asked again.
6. The first sync starts straight away. The popup shows **Syncing**, then **Synced** with the number
   of classes. If it says **Log into Canvas**, sign in to Canvas in a tab; the next Canvas page you
   open syncs again within a minute.

After a code change, run `npm run build` again and click the reload arrow on the extension's card
in `chrome://extensions`. To see the background worker's console, click **service worker** on that
card.

## When it syncs

The **full sync** (everything below):

- Right after pairing.
- Every 30 minutes (alarm `runway-sync`).
- When a Canvas page finishes loading, at most once every 10 minutes (once a minute after a
  signed-out attempt, so signing in is picked up quickly).
- When you click **Sync now** in the popup.

The **announcement check** (alarm `announcement-check`, every 15 minutes; contract 3.2
"Announcement check", brief `docs/task-briefs/arnav-c5-announcement-check.md`):

- Reads the last 14 days of announcements for the courses the last full sync sent: one request
  with every course's `context_codes[]`, or, if Canvas refuses that or an item does not say its
  course, one request per course. `per_page=100`, pages followed. The API only, never the page,
  so nothing is marked as read.
- Posts a light payload to the same `POST /api/ingest/sync`: `canvasHost`, `capturedAt`,
  `courses` with only `id` and `name`, `announcements` in full (title and body verbatim, never
  stripped, trimmed or cleaned; `postedAt` with its source; `authorId`, `authorName`), and
  `sourceErrors` only when something failed. The backend keeps everything the full sync stored.
- Never runs beside a full sync or another check (a full sync asked for meanwhile waits for the
  check). Before the first full sync it does nothing (it needs the course list).
- Posts nothing when Canvas is signed out (the popup says "Log into Canvas"), when every read
  failed (so an empty list is never sent because of a failure), or when Runway cannot be reached
  (it waits for the next alarm; no retry loop). A course whose read fails gets a `sourceErrors`
  entry; the others are posted. A post over the backend's size limit is left out with a
  `too_large` entry, never truncated.
- Runway answering 401 (device removed) forgets the token and stops both alarms.
- The popup shows "Checked announcements 4 min ago" under the sync line.

Both alarms are created only when missing (on install, browser start and pairing), so a
service-worker restart does not push the next run back.

Every course in the full sync carries `termStart`, `termEnd` and `timeZone` (the verifier's date
window needs them): the zone comes from the course list, else the single-course read, else the
browser's own zone.

## What it reads (all GET, all the student's own)

Per course (only current academic courses the student takes; others, including past courses whose term ended over 14 days ago but which Canvas still lists as active, are skipped and counted, never named):
assignments with `all_dates` and score statistics, assignment groups and drop rules, own submissions
and comments, own enrollment grade, teachers and TAs with their custom role names, visible tabs,
the syllabus body, announcements in the term window (term dates, else the course's, else its
assignment dates, else the last 120 days), course calendar events (`type=event`), and modules.

Where else a syllabus may be: before the modules, each class's front page (`/front_page`) and a Pages and a Files search for "syllabus", "grading" and "course info" (`?search_term=`, 10 results each). A page found this way is read; a file found this way is recorded as metadata only. A 404 (no front page) is not an error.

Documents: links in the syllabus body and module items, syllabus candidates first (titles such as
"syllabus", "schedule", "grading", or items indented under such a SubHeader), then the rest with
exam and homework titles first. Pages are read by id (`/api/v1/courses/<id>/pages/<slug>`, which
works even when the Pages tab is hidden); a syllabus page's links are followed two hops at most,
and a page is never read twice. Budgets: 60 documents and 30 files per course. Links that leave
Canvas (Google Docs, course sites, Gradescope) are recorded, never fetched.

## Rules it keeps (spec section 2)

- **GET only** to Canvas, and only to the paired Canvas host (`src/canvas/http.ts` refuses anything
  else before a request leaves; `tests/http.test.ts` and `tests/crawl.test.ts` check every request).
- **Two sites only.** Every request goes through `src/guard.ts`, which allows only `https://` on the
  paired Canvas host and the paired Runway address and refuses anything else before the network is
  touched (`tests/guard.test.ts`).
- **No cookies, tokens or passwords leave the browser.** Canvas calls use the browser's own session
  (`credentials: "include"`); Runway calls use `credentials: "omit"` and only the device token, in
  `Authorization: Bearer`. The token lives in `chrome.storage.local` and never reaches the popup.
- File download URLs are never sent (they carry a `verifier` token); a file is sent as its Canvas
  page URL and metadata.
- Canvas text is copied verbatim and never interpreted or rendered as HTML. Page text is converted
  to plain text for the documents list.
- One failing source (a hidden tab's 404, a 403) becomes a `sourceErrors` entry with ids, a status
  and a reason code only; the rest of the sync is sent. A signed-out session stops the sync and
  nothing is sent. `X-Rate-Limit-Remaining` under 100 stops further reads; what was read is sent.
- The backend rejects an over-limit payload rather than truncating it, so `src/canvas/limits.ts`
  drops an over-limit item (with a `too_large` entry) and removes references the backend would
  reject (a group or assignment that failed to load).
- Permissions: `storage` and `alarms`; host access to `localhost` up front, and to the Canvas and
  Runway sites only when the student pairs (`optional_host_permissions`). No `cookies`, `tabs`,
  `webRequest`, `scripting` or content scripts (`tests/guards.test.ts`).

## Develop and test

```bash
cd extension
npm ci
npm test            # vitest: 109 tests on synthetic recorded Canvas responses
npm run typecheck   # source and tests
npm run lint        # oxlint
npm run build       # dist/ (what Chrome loads)
```

- `tests/fixtures/canvas.ts` is a fake Canvas: synthetic responses shaped like the real API (the
  `while(1);` prefix, stubs, `author: {}`, null `posted_at`, paging with `Link`, hidden tabs, a
  module whose items were cut short, two pages that link each other). No real course data.
- `tests/fixtures/expected_payload.json` (full sync) and `expected_light_payload.json`
  (announcement check) are what the extension must produce from it. The backend test
  `backend/tests/ingest/test_extension_payload.py` validates and ingests the same files (the check
  after a full sync must change no stored row), so a field renamed on one side fails on both. After a deliberate change: `UPDATE_EXPECTED=1 npm test`, then
  read the diff.
- CI: `extension-lint` (type check and oxlint) and `extension-tests` (vitest and build).

## Not done yet

- **Syllabus files (A6).** After each full sync the extension downloads the syllabus file of each
  class (a PDF first, then a Word file, then a text or HTML file; at most two per class, 10 MB each)
  with one GET from the student's own Canvas session and sends its bytes to `POST /api/ingest/files`;
  the backend reads the text. A file counts as a syllabus when its name (or the link that led to it)
  says "syllabus", or when it is the one file the Syllabus tab links to; a formula sheet, rubric,
  make-up form or reading list is skipped. A file already sent (same size and date) is not sent again,
  a login page that arrives instead of a PDF is not sent, and a failure leaves the file for the next
  sync. A file that is locked, too large, a scan or password-protected is reported on the class page
  and the student pastes the text instead.
- **Not verified against a real Canvas:** that the redirect from a file's download link to Canvas's
  file storage works from the extension (the host may need a `host_permissions` entry; spec 3.4).
  If it fails the file is left for the next sync and the paste box stays the fallback.
- **The HTML Syllabus page** (`/courses/<id>/assignments/syllabus`, spec 3.3 step 2) is not loaded:
  a service worker has no DOM to read it with. The syllabus body and module pages cover the
  surveyed courses.
- **A per-course on/off switch** in the popup (spec 3.1) for a real class whose term name does not
  look academic. The check reads the courses the last full sync kept.
- Whether this Canvas accepts several `context_codes[]` in one announcements request is not yet
  seen on a real Canvas (the fallback covers both answers).
- Not yet run against a real Canvas: that is the acceptance check (load it, pair, sync).
