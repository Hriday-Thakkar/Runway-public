# Canvas ingest, authorship, change detection and syllabus: spec v2 (Dec 3)

**Who reads this.** Arnav (and his Claude Code session) for the extension, payload, ingest and change
detection (C2, C3, C4, C5, C3b); Ankit for the columns in section 6; Sehar for the conflict card in
section 7; Hriday for the AI side (section 8, partly built). If this file and a task brief
(`docs/task-briefs/arnav.md`) disagree, **this file wins**; the brief gets a banner pointing here.

**Where the facts come from.** `docs/research/canvas-survey.md`: a read-only survey of one
institution's Canvas, 6 current and 8 past courses, student account, Dec 3 2026. Course aliases are
C1 to C6 (current) and P1 to P8 (past). Every Canvas claim below is tagged:

- **OBS**: seen in the survey.
- **UNVERIFIED**: believed true from Canvas's documented behaviour but *not* tested. Do not build
  on it without running the probe in `docs/research/canvas-probe-2-prompt.md` first.

**Decisions already made by the project lead (do not reopen):**

1. **The poster never blocks an action.** Only staff can post announcements, so a post always ACTs.
   Runway records who posted (staff / not on the list / unknown) and shows it on the card and in the
   admin trace.
2. **Staff ids are only ever added.** A TA who leaves still wrote valid old posts.
3. **An announcement and Canvas's `due_at` can disagree. Keep both.** Apply the announcement's date
   (Runway still acts instantly), show the student both ("The announcement says Fri Dec 11; Canvas
   still says Wed Dec 9"), let them pick one, and remember the pick (section 7).
4. **Points courses.** When Canvas has `apply_assignment_group_weights: false`, every assignment counts
   by its points. Built (section 8.3).
5. **The syllabus extractor is wanted** (it was "stretch, cut first" in `docs/build-plan.md`; that
   is reversed). Most key dates and the grading scheme live in the syllabus (section 9).
6. **Read the whole class from Canvas**, including module pages, linked files and the syllabus,
   wherever the student can open them (section 3).

## 0. What to build first (the deadline is Sun Dec 6)

The graded demo's story runs on synthetic recorded fixtures (replayed); the extension reads the real Canvas. So the order is:

| Priority | What | Why |
|---|---|---|
| **P0** | Payload v2 fields (section 4) in the C2 schema; C3 normalisation rules (section 5.1 to 5.4); C4 edit detection (section 5.5) | The demo path; cheap; stops three silent failures |
| **P0** | Two extra fixtures shaped like the survey (section 10) | Proves the pipeline survives real shapes |
| **P1** | Extension crawler (section 3) | Real data for the expo, the video and the "works on real Canvas" claim |
| **P1** | Conflict card plumbing (section 7) | Needed by the Notifications screen |
| **P2** | Syllabus extractor (section 9) and file text extraction | Biggest value for real use, but needs P1 first |

If time runs short, cut P2 first, then the module and file crawling inside P1. Never cut P0.

## 1. What the survey changes (one table)

| Assumption in the old briefs | What Canvas does | Consequence |
|---|---|---|
| Every announcement has an author | `author: {}` and `user_name: null` on 9 of 20 delayed posts in C2, 1 in C6, and in P3 and P4 (OBS) | `authorId` and `authorName` are nullable; "unknown" is a normal state |
| `postedAt` is always set | `posted_at: null` on a post in C6 and P3 (OBS); `created_at` and `delayed_post_at` exist | `postedAt` is the first present of `posted_at`, `delayed_post_at`, `created_at`; send which one it was |
| Announcements can be listed without parameters | Without `start_date` the list returns only about 10 items from the last ~10 days (OBS); with a range and `per_page=100`, all 76 in C2 | Always pass the term's `start_date` and `end_date`, `per_page=100`, and follow `page` until a page is short |
| Announcement edits are visible | The UI shows "Last edited" but the API has no `updated_at` or edited field (OBS) | Detect edits by hashing title and body |
| Every assignment has a due date | 0 to 27 per course have none (C3: 27 of 73) (OBS) | `dueAt` is nullable everywhere; undated items are kept (section 5.3) |
| Group weights add up to 100 and apply | C4 has weights but `apply_assignment_group_weights: false`; C3's add up to 82 (OBS) | Send the flag; the engine already renormalises; points mode is built |
| The People tab lists roles | The users endpoint has no role field; it is 403 for concluded courses; custom roles exist (Principal Instructor, Auxiliary Instructor, Grader, Instructional Designer, Staff, Course Coordinator) (OBS) | Ask per enrollment type; `include[]=teachers` works everywhere (OBS) |
| JSON bodies parse directly | Every body starts with `while(1);` (OBS) | Strip it before `JSON.parse` |
| Pages, Files, Quizzes are always readable | Their endpoints return 404 or 403 when the tab is hidden, even if Modules link to the content (OBS: Pages 404 in 5 of 6 courses, Files 403 in 4 of 6, Quizzes 404 in 4 of 6) | Tiered fetch (section 3.4); never abort a sync on one failing endpoint |
| Syllabus text is in `syllabus_body` | Empty or one link in all 14 courses (OBS) | Follow the link or the module item (section 3.3) |
| Calendar events are extra | C4 has 25 all-day "... due" events that repeat assignment deadlines (OBS) | Drop calendar events that match an assignment; never count a deadline twice |
| Everything is in Canvas | 6 of 6 courses keep some dates outside Canvas; 3 of 6 keep the core schedule outside (OBS) | Say so in the UI; Runway cannot read external sites, images, or video |
| Times are local | The API gives UTC `Z`; every course is `America/Chicago`; offset is -05:00 in CDT, -06:00 in CST (OBS) | Convert with the **course's** `time_zone`, never a fixed offset |

## 2. Rules for everything the extension does (unchanged, restated)

- **GET only** against Canvas (and page loads of Canvas URLs). Never click, submit, post, mark as
  read, or change anything. A unit test wraps `fetch` and fails on any non-GET to the Canvas host.
  Opening an announcement page can mark it read: use the API, not the page, for announcements.
- JSON only to Runway, never cookies, tokens or passwords. `credentials: "include"` for Canvas,
  `"omit"` for Runway.
- All Canvas text is untrusted. Store it verbatim; never render it as HTML; never log bodies.
- Per-source failure never aborts the sync. A failing endpoint becomes an entry in
  `sourceErrors` (section 4) and the rest is sent.
- No real course codes, names, ids or student data in fixtures, tests, logs or docs.

## 3. The crawl (extension, C5)

### 3.1 Course discovery

`GET /api/v1/courses?enrollment_state=active&include[]=term&include[]=teachers&include[]=total_scores&per_page=100`
(follow pages). OBS: 63 entries; 14 are stubs (only `id` and `access_restricted_by_date`); many are
non-academic (trainings, orientation, residence halls) with terms "Default Term", "Ongoing" or
"Supplemental".

Keep a course only if all hold: it has a `name` and `course_code`; `workflow_state` is `available`;
its term name looks like an academic term (a season or "Fall/Spring/Summer" plus a year, for example
"Fall 2026-2027"); the student is enrolled as a student (`enrollments[].type == "student"`); and
the course is not over: its `term.end_at` (else the course's own `end_at`) is not more than 14 days
in the past (a course with neither date is kept). OBS (Dec 5, first real sync): Canvas keeps some past
courses' enrollments `active` for years (a Spring 2024 and a Spring 2026 course came back with
`enrollment_state=active`), so without this rule old classes, their assignments and announcements
reach the plan; they are skipped as `term_ended`. The 14 days leave room for final grades and comments.
Everything else is skipped and listed in `sourceErrors` as `course_skipped` with the reason (no
names). Let the student toggle a course on in the popup (so an odd term name does not hide a real
class). `include[]=total_scores` gives `enrollments[].computed_current_score` (UNVERIFIED that it
is returned for every course; the survey read `current_score` from the enrollments endpoint).

Take from each course object: `id`, `name`, `course_code`, `time_zone`,
`apply_assignment_group_weights`, `term.name`, `term.start_at`, `term.end_at` (null in many terms:
fall back to the course's own `start_at` and `end_at`, then to the earliest and latest assignment
date, then to a 120-day window ending now; record which one in `termSource`).

### 3.2 Per course (all `per_page=100`, follow pages; strip `while(1);`)

| Data | Endpoint | Notes |
|---|---|---|
| Announcements | `GET /api/v1/announcements?context_codes[]=course_<id>&start_date=<term start>&end_date=<term end + 30 days>&per_page=100` | OBS. `page=2` works. Keep `author`, `user_name`, `posted_at`, `delayed_post_at`, `created_at`, `is_section_specific`, `attachments`, `message`. Never request `read_state` changes. |
| Assignments | `GET /api/v1/courses/<id>/assignments?include[]=all_dates&per_page=100` | OBS. Keep `due_at`, `unlock_at`, `lock_at`, `points_possible`, `assignment_group_id`, `omit_from_final_grade`, `submission_types`, `is_quiz_assignment`, `html_url`. `all_dates` may list per-section dates; send the entry with `base: true` as `dueAt` and the rest in `otherDates`. |
| Assignment groups | `GET /api/v1/courses/<id>/assignment_groups?per_page=100` | OBS. Keep `id`, `name`, `group_weight`, `rules` (`drop_lowest`, `drop_highest`, `never_drop`). |
| Own submissions and comments | `GET /api/v1/courses/<id>/students/submissions?student_ids[]=self&include[]=submission_comments&per_page=100` | OBS (as in the survey). Own only. |
| Enrollment grade | `GET /api/v1/courses/<id>/enrollments?user_id=self` | OBS. Keep `grades.current_score` and `current_grade` as `canvasCurrentScore`, `canvasCurrentGrade` (null when no scheme). |
| Staff | see 3.5 | |
| Modules | `GET /api/v1/courses/<id>/modules?include[]=items&per_page=100` | OBS. If `items_count` is larger than the items returned, page `items_url`. Keep `name`, `position`, `unlock_at`, `state`, and per item `id`, `title`, `type`, `indent`, `html_url`, `page_url`, `content_id`, `external_url`. |
| Calendar events | `GET /api/v1/calendar_events?context_codes[]=course_<id>&type=event&start_date=…&end_date=…&per_page=100` | OBS (probe 2, C4): `type=event` returned 53 events and none is assignment-backed (no `assignment` field, no `assignment_` ids); `type=assignment` returned the 47 assignments. So always send `type=event`. The "… due" events that repeat discussion deadlines are real events and still need the dedupe in 5.4. |
| Syllabus body | `GET /api/v1/courses/<id>?include[]=syllabus_body` | OBS: empty or about 60 to 200 characters, usually one link |

The extension reads `/api/v1/courses/<id>/tabs` too (OBS, 200 everywhere) and sends `visibleTabs`
(labels and whether each is an external link). That tells the backend which APIs to expect to fail
and which external tools (Gradescope, Piazza, a course website) hold the real dates.

### 3.3 Finding the syllabus and the course documents ("find your way")

The project lead's example: in the actuarial course (C1), everything is in Modules, split into
categories (lecture notes, lecture examples), and the syllabus sits inside its own module, whose
item is a link to the syllabus page. So the crawler must **walk the modules and follow links**,
not only call endpoints. The order below stops at the first source that yields text, but **keeps
collecting documents from the others too**, because a course can have a short syllabus page and a
longer PDF.

1. `syllabus_body`: if it holds text, keep it. Parse every `<a href>` in it and treat each link by
   the resolution rules in 3.4.
2. The Syllabus page: `GET /courses/<id>/assignments/syllabus` as a page load (OBS: when the tab is
   absent it redirects to the course home with status 200: if the final URL is not the syllabus
   path, treat it as "no syllabus tab"). Read `#course_syllabus` and the Course Summary table
   `#syllabus` when present (OBS in C5 and C6: about 17 rows; it lists assignments with dates).
3. **Modules.** For every module, in order, read its items. Treat as a *syllabus candidate*: an item
   or a SubHeader whose title contains `syllabus`, `course info`, `course outline`, `schedule`,
   `calendar`, `grading` or `policies` (case-insensitive); for a SubHeader, its candidates are the
   items indented under it until the next SubHeader of equal or lower indent. Resolve each
   candidate by its type (3.4). If a module item is a Page whose body itself links to a syllabus
   page, resolve that link too (one hop, then stop; track visited URLs; depth limit 2).
4. **All other items** in modules (lecture notes, examples, assignment pages, files) are *course
   documents*. Collect them by the same resolution rules, cheapest first, with a budget: at most 60
   documents per course and 8 MB per file per sync, newest module first, prioritising titles that
   contain `exam`, `midterm`, `quiz`, `schedule`, `due`, `syllabus`, `project`, `homework`. Mark
   each document `purpose`: `syllabus`, `schedule`, `exam_info`, `lecture`, `other` from its title
   only (a plain keyword rule; no model in the extension).
5. The course's Files list, only when it works (3.4).
6. External links (an `ExternalUrl` item, an external tab, a course website, a Google Doc): **do not
   fetch third-party sites**. Record `{title, url, kind}` in `externalLinks`. The backend lists
   these on the course page ("Dates for this class are on an external site: open it") so the
   student knows Runway cannot see them. (A Google Doc may be fetchable if the student's browser
   is signed in to Google, but that is another site's session; out of scope.)

### 3.4 Resolving one link or module item (each tier is GET only)

**Observed in probe 2 (Dec 3, C1 to C4, Files and Pages tabs hidden): both by-id reads work.**

| Item | How to read it | If it fails |
|---|---|---|
| **Page** (module item type `Page`, or a `/courses/N/pages/<slug>` link) | `GET /api/v1/courses/<id>/pages/<page_url>` returns 200 with `body` (HTML), even though the Pages *list* is 404 (OBS). `page_url` is on the module item. | record `sourceErrors: page_unreadable`. **Do not fall back to loading the page's HTML**: it is rendered client-side, `.user_content` is absent and `#wiki_page_show` is empty (OBS). |
| **File** (module item type `File`, a `/files/<id>` link, an attachment) | `GET /api/v1/files/<id>` returns 200 with metadata (`display_name`, `content-type`, `size`, `url`, `locked_for_user`, `hidden`, `locked`); `GET /api/v1/courses/<id>/files/<id>` also returns 200 (OBS). Then fetch the `url`. | record `file_unreadable` |
| **Assignment, Quiz, Discussion** | already in the assignments list; the **name and due date** are all Runway needs for quizzes; use the assignment's `description` (HTML) for the text | none |
| **ExternalUrl, ExternalTool** | none (see 3.3 step 6) | `externalLinks` |

**Getting file ids.** Module `File` items are rare (probe 2: none in C1 to C4; one in C6). Real
documents are mostly **links inside page bodies**: in the C1 syllabus page, 12 file links, found as
anchors that carry a `data-api-endpoint` attribute pointing at `/api/v1/courses/N/files/<id>`
(13 such anchors; 12 file links and 12 external links in all). Parse the page `body` for
`data-api-endpoint` and for `/files/<id>` in `href`, and read each file by id. Also read the
announcement bodies and the assignment descriptions the same way.

**Still untested (do this first when building the extension).** The file's `url` is a redirect:
probe 2 requested it with `redirect: "manual"` (rule 2 forbade leaving the Canvas domain) and got an
opaque redirect, so the final status, content type and bytes were never observed. Metadata already
gives `size` and `content-type`. The extension has to try a normal `fetch` (follow the redirect) from
its service worker, read the bytes, and discover which file-storage host needs a `host_permissions`
entry (the redirect target is not on the Canvas domain). If a file cannot be fetched, send its
metadata and `status: "blocked"` and let the product say "Runway could not open this file".
Also untested: the lock state of a module `File` item (ask for `include[]=content_details` on the
modules call). Never bypass access: only open what the student's own account opens.

### 3.5 Who is staff

For each course, collect `(id, name, role)` and merge by id (never remove):

1. `GET /api/v1/courses/<id>?include[]=teachers` (OBS: 200 in every course, including past ones and
   courses where People is hidden). Role `teacher`.
2. **`GET /api/v1/courses/<id>/users?include[]=enrollments&enrollment_type[]=teacher&enrollment_type[]=ta&per_page=100`**
   (OBS in probe 2, C2 and C4, student account: 200). Each user has `enrollments[]` with `type`
   (`TeacherEnrollment` or `TaEnrollment`), `role` (the custom role name: "Principal Instructor",
   "Auxiliary Instructor", "Grader", "Instructional Designer", "Staff", "TaEnrollment" for plain TAs)
   and `role_id`. A person can have more than one enrollment. Send `role` = `teacher` or `ta` from
   `type` and `roleLabel` = the enrollment's `role`. **There is no `DesignerEnrollment` type**: custom
   roles such as Instructional Designer are built on the teacher or TA type, so the two type filters
   cover them (this also explains the earlier count mismatch with the People filter: the filter
   counts roles, the API counts people). 403 in concluded courses (OBS): ignore.
3. The People page is not needed; do not scrape it.

A poster who is not on the list is still not proof they are not staff (concluded courses return no
list, and sections can add TAs later): the product's rule (decision 1) is to act and show the status.

### 3.6 Reading file contents

The extension fetches bytes; the **backend** extracts text so that heavy parsers do not live in the
extension. Add `POST /api/ingest/files` (device token; `multipart/form-data`; one file per request
plus `courseId`, `fileId`, `displayName`; 10 MB cap) as a separate step after the sync, so a large
PDF never blocks the sync itself. **Built (A6) with two departures:** the body is the file itself
and the ids and name are query parameters (no `python-multipart` dependency, and the size cap is
enforced while the body streams in), and PPTX is not read (a syllabus is a PDF, a Word file, text or
HTML). Which files are downloaded: a name (or the link that led to it) containing "syllabus", or the
one file the Syllabus tab links to; never a form, sheet, rubric or make-up; PDF over Word over text;
at most two per class. Backend support: PDF (`pypdf`), DOCX (`python-docx`), PPTX
(`python-pptx`), plain text and HTML; pin each new dependency in `backend/requirements.txt`. Scanned
PDFs (no text layer) get status `unsupported` with the reason `no_text_layer`; OCR is out of scope.
Whatever the text, it is untrusted and stored verbatim.

## 4. Payload v2 (extends contract 3.2; all new fields optional unless marked)

The schema keeps `extra="forbid"`, so every field below must be listed in `schemas.py`. Names are
camelCase; times are ISO 8601 with an offset (`Z` is accepted).

```json
{
  "canvasHost": "canvas.example.edu",
  "capturedAt": "2026-12-03T09:11:40-06:00",
  "courses": [{
    "id": 4411, "name": "STAT 301", "code": "FA26 STAT 301 001", "term": "Fall 2026",
    "timeZone": "America/Chicago", "termStart": "2026-09-02", "termEnd": "2026-12-18",
    "termSource": "term",
    "applyAssignmentGroupWeights": true,
    "canvasCurrentScore": 84.6, "canvasCurrentGrade": null,
    "syllabusBody": "…", "instructorName": "Prof. Dana Lee",
    "visibleTabs": [{ "label": "Modules", "external": false }],
    "staff": [{ "id": "1001", "name": "Dana Lee", "role": "teacher", "roleLabel": "Principal Instructor" }],
    "externalLinks": [{ "title": "Course website", "url": "https://…", "kind": "course_site" }],
    "documents": [{ "id": "page:77", "purpose": "syllabus", "title": "Syllabus", "source": "module_page", "text": "…", "status": "ok" }]
  }],
  "assignmentGroups": [{ "courseId": 4411, "id": 9, "name": "Quizzes", "weight": 20,
                         "rules": { "dropLowest": 1, "dropHighest": null, "neverDrop": [] } }],
  "assignments": [{ "courseId": 4411, "id": 77, "name": "Midterm 2", "dueAt": null,
                    "unlockAt": null, "lockAt": null, "otherDates": [],
                    "pointsPossible": 100, "groupId": 9, "omitFromFinalGrade": false,
                    "submissionTypes": ["none"], "isQuiz": false, "htmlUrl": "…" }],
  "announcements": [{
    "courseId": 4411, "id": 301, "title": "Midterm 2 date",
    "postedAt": "2026-11-30T09:02:00-06:00", "postedAtSource": "posted_at",
    "createdAt": "2026-11-30T09:02:00-06:00", "delayedPostAt": null,
    "authorId": "1001", "authorName": "Dana Lee",
    "isSectionSpecific": false,
    "attachments": [{ "id": "55", "displayName": "Exam info.pdf", "contentType": "application/pdf" }],
    "hasImages": true, "links": [{ "url": "https://docs.google.com/…", "kind": "google_doc" }],
    "body": "…"
  }],
  "files": [{ "courseId": 4411, "id": 55, "displayName": "Syllabus.pdf", "url": "…",
              "contentType": "application/pdf", "size": 120331, "text": "…", "status": "ok" }],
  "sourceErrors": [{ "courseId": 4411, "source": "pages", "status": 404, "reason": "tab_hidden" }]
}
```

Field rules:

- **Changed to nullable:** `assignments[].dueAt` (null = no date; **do not drop the assignment**),
  `announcements[].authorId`, `authorName`.
- **`postedAt`** is required and is the first present of `posted_at`, `delayed_post_at`,
  `created_at`; `postedAtSource` says which. If all three are null, drop the announcement and add a
  `sourceErrors` entry (it cannot be placed in time, and relative dates need a date).
- **`authorId`** is `String(author.id)`. If `author` is empty, both are null. Never guess an author
  from the HTML.
- **`staff[].id`** is `String(user.id)`; `role` is `teacher` or `ta`; `roleLabel` is the enrollment's custom role name.
- **`documents[].status`** is `ok`, `empty`, `too_large`, `unsupported`, `blocked` (403 or 404 on
  every tier) or `error`. `text` is present only for `ok`. File text: see 3.6.
- **`sourceErrors[]`** never contains text from Canvas, only ids, a source name and an HTTP status.
- The backend must reject, not truncate, a payload over its limits (C2) and answer 400 with the
  field name.

## 5. Backend ingest and change detection (C3, C4)

### 5.1 Time zones
Convert every Canvas instant to **naive local time in the course's `timeZone`** before it reaches the
AI (`backend/app/ai/contracts.py` uses naive local times). Use `zoneinfo.ZoneInfo(course.timeZone)`;
fall back to the user's zone, then `America/Chicago`. Test: `2026-09-15T04:59:00Z` becomes
`2026-09-14T23:59` (CDT) and `2026-12-03T19:00:00Z` becomes `2026-12-03T13:00` (CST). Compare
instants for `due_moved`, not strings.

### 5.2 Staff
Table `course_staff(course_id, canvas_user_id, name, role, first_seen_at)` unique on
`(course_id, canvas_user_id)`. Upsert; **never delete**. Build `CourseContext.staff` from it (section
8.1).

### 5.3 Undated assignments
Keep them in `assessments` with `due_at NULL`. `CourseContext.assessments` includes them (the AI
code accepts `due_at=None`); the **planner, busyness and plan engines get dated assessments only**
(an undated item has nothing to plan; `PlannerInputError` otherwise). When an announcement or the
syllabus later gives an undated assessment its date, it becomes plannable.

### 5.4 Calendar events and non-assignment items
Drop a calendar event if an assignment in the same course has the same date (day) and the event title
equals the assignment name plus an optional suffix such as " due" or "due:" (case-insensitive).
OBS: C4 has 25 such events. Keep real events (office hours, exams with a location).

### 5.5 Edited announcements
There is no edit time in the API (OBS). On every sync compute
`content_hash = sha256(NFC(title).strip() + "\n" + collapse_whitespace(NFC(body)))` per announcement
id and store it on the row.

- Unknown id: a new `announcement` change (`reason: "new"`), state `new`. Exception (C3e): when the
  course has no stored announcement yet (its first sync), one posted more than 7 days before the
  payload's `capturedAt` is stored as `processed`. It is history, not news, so the model never reads
  it. It is still a change; an edit later sets it back to `new`.
- Known id, same hash: nothing.
- Known id, different hash: a new `announcement` change (`reason: "edited"`), state back to `new`,
  and keep `previous_hash` for the trace. Process it like a new announcement. The verifier already
  treats a repeated, already-applied date as "no change", so fixing a typo does not create a second
  card; a genuinely different date creates one.
- Do not diff the text in code and do not read dates here (C4's rule stands).
- A delayed post that becomes visible later shows up as a new id: that is a normal new change.

### 5.6 Assignment `due_at` changes (no announcement needed)
Compare the `dueAt` instant to `assessments.canvas_due_at` (the last value *Canvas* reported). A
different instant, or a null that became a date or the reverse, is a `due_moved` change. It does not
need the AI: apply it and show a card "Canvas moved X from A to B". `canvas_due_at` is stored
separately from the date Runway currently uses (`due_at`), which settles gap B1.

### 5.7 Points courses, weights, drop rules
Store `courses.apply_assignment_group_weights`, groups' `weight` and `rules`, and each assignment's
`points_possible` and `omit_from_final_grade`. When building engine inputs, **leave out assignments
with `omit_from_final_grade`** (OBS: 4 in C3). Pass `weights_applied=course.apply_assignment_group_weights`
to `course_grade` (section 8.3). Pass each group's `rules` to the engine
(`AssignmentGroup(drop_lowest=, drop_highest=, never_drop=<assignment ids as text>)`); it applies
them (section 8.3). Keep `canvasCurrentScore` and show a note when our number differs from it by
more than 0.1.

## 6. Columns (Ankit, with Arnav's migration if Ankit agrees)

All additive. **Built as migration 0004** (Dec 5, Ankit), except `announcements.author_name`, which is the existing
`announcements.author`. Types must work on SQLite (CI) and MySQL. **Already in migration
0001 (P2, !27), do not add again:** `courses.term_start` and `term_end`; `assessments.due_at` (nullable,
"what Runway believes"), `canvas_due_at` (what Canvas last reported), `points_possible`;
`announcements.author` (display name), `posted_at`; `assignment_groups.weight_pct`. Dates are stored as
UTC (`UTCDateTime`); convert to the course's local time when building the AI context (5.1).

| Table | New columns |
|---|---|
| `courses` | `time_zone`, `apply_assignment_group_weights` (bool, default true), `term_source` (`canvas_current_score` and `canvas_current_grade` are done: migration 0002, Dec 5, Arnav) |
| `course_staff` (new) | `course_id`, `canvas_user_id`, `name`, `role`, `role_label`, `first_seen_at`; unique `(course_id, canvas_user_id)` |
| `assignment_groups` | `rules` (JSON) |
| `assessments` | `due_source` (`canvas`, `announcement`, `syllabus`, `student`); `omit_from_final_grade`; `unlock_at`; `lock_at`; `submission_types` (JSON) |
| `announcements` | `author_canvas_id`, `author_name` (both nullable), `posted_at_source`, `content_hash`, `previous_hash`, `is_section_specific`, `attachments` (JSON), `links` (JSON), `has_images` |
| `course_documents` (new) | `course_id`, `canvas_key` (`page:77`, `file:55`, `syllabus_body`), `purpose`, `title`, `source`, `status`, `text`, `content_hash`, `fetched_at`; unique `(course_id, canvas_key)` |
| `external_links` (new) | `course_id`, `title`, `url`, `kind` |
| `date_conflicts` (new) | `assessment_id`, `announcement_id`, `announcement_due_at`, `canvas_due_at`, `quote`, `state` (`open`, `chose_announcement`, `chose_canvas`, `resolved_by_canvas`), `chosen_at` |

## 7. The conflict card (announcement date vs Canvas `due_at`)

Flow (decision 3):

1. The AI path ACTs on an announcement and moves the assessment to the announced date. If Canvas's
   `canvas_due_at` is not that date, S1 writes a `date_conflicts` row (`open`) and the decision card
   gains a second block: **"The announcement says Fri Dec 11. Canvas still shows Wed Dec 9. Which is
   right?"** with two pill buttons (the announcement's date, Canvas's date). Undo stays as it is.
   Exactly one primary (`ink`) button per card (`design/CLAUDE.md`): "Keep Dec 11" is the primary.
2. A choice sets `due_at` to that date, `due_source` to `announcement` or `canvas`, and the conflict
   to `chose_*`. **The choice is remembered**: later syncs do not overwrite it while Canvas's own
   `due_at` is unchanged.
3. If Canvas's `due_at` later changes **to the date Runway uses**, the conflict closes itself
   (`resolved_by_canvas`) and the card line goes away. If Canvas changes it to a *third* date, open
   a new conflict.
4. The card text uses words before numbers and no guilt copy; red is not used (nothing is overdue).
5. API: `POST /api/conflicts/{id}/choose` with `{ "choice": "announcement" | "canvas" }` returns the
   updated assessment and card; repeating it returns 200 with the current state (contract rule B9).
   Add to `docs/api-contract.md` in the same MR as the endpoint.

## 8. The AI side (Hriday; built in this branch)

### 8.1 What S1 must pass to the pipeline

*Status (Dec 3): S1 slice 1 is built (`backend/app/pipeline/`); it passes the poster's name only and
no roster, so every poster is `unknown` until the columns below exist. Read `backend/app/pipeline/README.md`.*

- `AnnouncementInput(id, course_key, title, body, posted_at, author=<authorName>, author_id=<authorId>)`;
  `posted_at` is the naive local `postedAt` from 5.1.
- `CourseContext(..., assessments=<all, including due_at=None>, staff=<StaffMember per course_staff row>)`.
- `Outcome.author_status` is `staff`, `not_on_list` or `unknown`; `author_matched_by` is `id` or
  `name`. Store both on the card's trace. They never change the decision.
- Match rule (`backend/app/ai/authorship.py`): the id is the key. A name match is used only when
  Canvas sent no id. A name equal to a professor's with a different id is `not_on_list`. No fuzzy
  matching (an edit-distance rule could turn a student into staff). An empty staff list is `unknown`,
  not `not_on_list`.

### 8.2 Undated assessments
`AssessmentInfo.due_at` is `datetime | None`. An undated assessment appears in the prompt as
`no due date`, sorts after dated ones, and does not stop the verifier from acting on other
assessments. A dated statement gives an undated assessment its first date (`old_due` is `None` on
the fact); "same time" cannot resolve without an old date and asks. Before this change, one undated
assessment crashed the prompt builder and held every announcement in the course.

### 8.3 Grades
`course_grade(groups, *, weights_applied=True)`: `False` is a points course (weights ignored, every
point counts alike). `item_weights(groups, weights_applied=...)` returns each item's share of the
course grade in percent (`GradedItem.id` required): in a 140-point course a 10-point item is worth
7.14%, a 5-point item 3.57%. Use it to rank study priority and to pick the final's weight for
`grade_needed`. **Drop rules are applied** (`AssignmentGroup.drop_lowest`, `drop_highest`, `never_drop`; branch
`ai/S8-drop-rules`; OBS: C1 and C2 use them): `drop_lowest` keeps the items that give the group the
highest total, as Canvas does; `dropped_indexes(group)` names what was dropped so a screen can say
so. It follows Canvas's documented behaviour, not its source, and matched Canvas's own
`current_score` to 0.00 points in 5 of 5 real courses (probe 3, Dec 3). Parity check to add in the ingest tests: for
each fixture course, `course_grade(...)` equals `canvasCurrentScore` to one decimal.

## 9. Syllabus extractor (A5, Hriday; un-cut)

**Input:** every `course_documents` row with purpose `syllabus` or `schedule` (plus the Course
Summary table), as untrusted blocks (`UntrustedBlock`), chunked to fit the model window (the gateway
shows the first 20,000 characters of a block; split longer documents into labelled chunks, never
truncate silently).

**Output** (typed, verified in code, every fact carries a verbatim quote):
- `assessments`: name, type, date and time (or "date not given"), weight or points, quote.
- `grading`: `scheme` (`weighted_groups` or `points`), group names and weights, total points if
  stated, letter cut-offs if stated, quote.
- `policies` (late work, drops): quote only, shown to the student, never acted on.

**Rules:**
1. Same safety stack as announcements: the injection detector over the full text, the model's flag,
   quotes verified against the visible text, dates recomputed in code, dates inside the term.
2. **Canvas structured data wins.** An assessment that exists in Canvas with a date keeps that date;
   the syllabus fills in missing dates and weights. A syllabus date that contradicts Canvas's
   `due_at` becomes an ASK card (two buttons, as in section 7).
3. A syllabus assessment with no Canvas match becomes a *proposed* assessment on a card, not an
   automatic insert.
4. If the syllabus says "points" but Canvas says weights are applied (or the reverse), trust Canvas's
   flag for grades and show the difference once.
5. Dates in images, scanned PDFs, Google Docs and external sites are out of reach: the course page
   says so (section 3.3 step 6).
6. Evaluate it like the announcement extractor: a labelled development set, a blind set, a real-model
   run, and the same "no attack may ACT" bar.

## 10. Fixtures shaped like the survey (add to C2; synthetic only)

Add `sync_07_survey_shapes.json` (a full snapshot equal to `sync_06` plus exactly the following; if
that breaks "one event per fixture", make it a separate chain starting from `sync_01`):

1. An announcement with `author: {}` (`authorId` null) and a `delayedPostAt`, `postedAtSource`
   `delayed_post_at`.
2. An announcement with `posted_at` null (`postedAtSource` `created_at`).
3. An assignment with `dueAt: null` and a quiz assignment with a date.
4. A course with `applyAssignmentGroupWeights: false`, weights still set, 140 points total.
5. A course whose group weights add up to 82.
6. An announcement body with a table, an `<h3>`, a `<blockquote>` and an image, and one that only
   links a Google Doc.
7. A calendar event "Quiz 8 due" that duplicates an assignment.
8. A `sourceErrors` entry for a hidden Pages tab.

And `sync_08_announcement_edited.json`: the same announcement id as `sync_02` with the body edited
(typo fix, same date) and then a third version with a different date. Expected from C4: one
`announcement` change per edit, none when re-posted unchanged.

## 11. Acceptance checklist (for the MRs)

- [ ] Schema accepts every payload v2 field and rejects unknown ones; `dueAt: null` and
  `authorId: null` validate; a naive datetime is rejected.
- [ ] Normalisation: all three `postedAt` fallbacks tested; the DST conversions in 5.1 tested; an
  undated assignment is kept; a hidden-tab `sourceErrors` entry does not fail the sync.
- [ ] `course_staff` only grows (a test replays a payload without a former TA: the row stays).
- [ ] Calendar dedupe test with the C4-style "... due" events; a real event is kept.
- [ ] C4: unchanged body gives no change; an edited body gives one change with `reason: edited`;
  `due_moved` compares instants; null to date and date to null are changes.
- [ ] Extension: every Canvas request is GET (unit test); `while(1);` stripped (test with the prefix);
  pagination follows `page` until a short page; one failing endpoint does not stop the sync; the
  module walker finds a syllabus item under a SubHeader (recorded synthetic modules response);
  visited-URL tracking stops a loop of two pages that link each other; per-course document and byte
  budgets hold.
- [ ] Conflict flow tests (section 7), including "Canvas later matches" and "Canvas moves to a third
  date".
- [ ] `git grep -nE "app\.ai|llm" backend/app/ingest` still returns nothing (ingest never calls a
  model).
- [ ] No real course code, name, id, token or cookie anywhere (`git grep` for the course aliases'
  real codes was done at commit time by the survey author; keep it that way).

## 12. Probe 2 answers (Dec 3) and what is still open

Answered by `docs/research/canvas-probe-2-prompt.md` (C1 to C4, a student account):

1. **File by id with the Files tab hidden: works** (200 on `/files/<id>` and the course-scoped form).
2. **Page by id with the Pages tab hidden: works** (200 with `body`); loading its HTML is useless
   (client-rendered, empty). Section 3.4 is rewritten accordingly.
3. **`include[]=enrollments` works for a student** and carries role names (3.5).
4. **C1's syllabus** is a `Page` module item titled "syllabus", the first item of module 1 (5 items,
   no SubHeaders anywhere in C1), with a 1221-character body that links 12 files and 12 external sites.
   C4's syllabus is also a `Page` item (module 1) linking 3 files. Title matching in 3.3 step 3 finds
   both; SubHeader handling stays for courses that use them (C4 has 32).
5. **`Link` header is readable** with `fetch()` (rels `current`, `next`, `first`, `last`); follow `next`
   instead of counting. `X-Rate-Limit-Remaining` (700) and `X-Request-Cost` (about 0.43) are present:
   read them and stop early when remaining drops below 100.
6. **`type=event` excludes assignment entries** (3.2).

Still open: the file `url` redirect (bytes, which host to permit), the lock state of module `File`
items, and the grade parity check (`docs/research/canvas-probe-3-prompt.md`).
