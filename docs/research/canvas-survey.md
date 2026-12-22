# Canvas structure survey (one institution, student view)

> Course codes are replaced by aliases (C1–C6 current, P1–P8 past). The alias key is kept out of the repo on purpose.

Survey date: 2026-12-03. Method: page loads of course pages plus `/api/v1/` URLs as plain GET page loads in the signed-in tab. Field names and counts were pulled out of each JSON response by a read-only script running in the page, so no values were written down. Nothing was clicked, submitted or changed. Opening 4 announcement pages may have marked them read. Two temporary sessionStorage keys were used to hold staff-id lists while counting, and both were removed at the end.

Labels: **OBS** = observed, **INF** = inferred (reason given), **N/O** = not observed / could not check (reason given).

---

## 1) Summary

**Five most important findings**
1. **Hiding a tab also disables its API.** When a tab is hidden, `/pages` and `/quizzes` return `404 "That page has been disabled for this course"` and `/files` returns `403`. This happens even when Modules link to those pages and quizzes (C1, C2, C4). Read Pages and Quizzes through module items and assignments, not through their own endpoints. (OBS)
2. **The announcements API has no edit timestamp.** No `updated_at` and no edited field appear in the list API or the single-topic API. The UI still shows "Last edited <date time>" (OBS, C2). To detect edits, hash `message` and compare it over time.
3. **The poster can be completely missing.** Some announcements have `author: {}` and `user_name: null`, and the UI then shows no name, no "Author" pill and no profile link. Seen on 9 of 20 delayed posts in C2, on 1 post in C6 (which also had `posted_at: null`), in P3 and in P4 (3 of 6). (OBS)
4. **The API omits older announcements unless you pass `start_date`.** Without `start_date`/`end_date`, `/api/v1/announcements` returned only 10 items, all from the last ~10 days. With an explicit range and `per_page=100`, it returned all 76 in C2. `page=2` works. (OBS)
5. **Real dates often live outside Canvas.** Assignments with no due date range from 0 to 27 per course. Examples: C3's real schedule sits behind one external URL, C6 has 0 assignments, and C2 uses 9 tabs that are external links (Gradescope, zyBooks, Top Hat, "Midterms and Projects"). (OBS/INF)

**Five biggest surprises**
1. Group weights can be misleading: C4 has nonzero `group_weight` values but `apply_assignment_group_weights: false`, and C3's weights add up to 82, not 100. (OBS)
2. Every past course returned an empty `syllabus_body`. Every current course returned either empty or under 200 characters, usually just one link to a file or page. (OBS)
3. The teacher/TA users endpoint returns **no role field**, and it returns **403 for concluded courses**. In past courses only `include[]=teachers` works, so TAs cannot be identified there. (OBS)
4. Institution-wide custom roles appear: "Principal Instructor", "Auxiliary Instructor", "Grader", "Instructional Designer", "Staff", "Course Coordinator" and others. (OBS)
5. C4 duplicates discussion deadlines as 25 all-day **calendar events** ("… due") alongside the real assignments, so an app could double-count them. (OBS)

---

## 2) Account and dashboard (A)

- **A1. Dashboard view.** OBS: the default is the list ("planner") view. Items are grouped by day and each has a "not marked as done" checkbox and an "Add To Do" button (neither was touched). A "Switch to new dashboard view" button is present, so the newer dashboard exists but is not active. The course pages, Grades, People and Announcements use React (InstUI) with generated `css-xxxx` class names: about 37 to 170 such elements per page, with the most on the announcement and assignment pages. The course nav (`#section-tabs`), Grades table (`#grades_summary`, `.final_grade`) and Syllabus (`#course_syllabus`, `#syllabus`) still have classic stable ids.
- **A2. Time zone.** OBS: the profile time zone and every course's `time_zone` are `America/Chicago`. On screen a due date reads "Assignment X, due Thursday, December 3, 2026 1:00 PM" or "DUE: 1:00 PM". On assignment lists it reads `Due Mon D at h:mmpm`. The API gives `2026-12-03T19:00:00Z` for that item, which is 1:00 PM CST (UTC−6), so screen and API agree. During daylight time (CDT) the offset is UTC−5. INF: the Sept dates such as `T04:59:00Z` are 11:59 PM CDT.
- **A3. To-Do and calendar.** OBS: the dashboard list mixes assignments, quizzes, graded discussions and **calendar events** (office hours, "Response post due" events). The calendar opens in month view and shows assignment entries (class `assignment`) and plain events. N/O: no assignment with several section due dates exists in any current course, so how those display could not be seen.
- **A4. To-Do and upcoming-events APIs.** OBS:
  - `/api/v1/users/self/todo` returned 200 with 10 items. Fields: `assignment(object), context_name, context_short_name, context_type, course_id, html_url, ignore, ignore_permanently, type`. The only `type` seen was `submitting`.
  - `/api/v1/users/self/upcoming_events` returned 200 with 12 items, of types `event` and `assignment`. Fields: `all_context_codes, all_day, all_day_date, assignment, blackout_date, child_events, child_events_count, comments, context_code, context_color, context_name, created_at, description, duplicates, end_at, hidden, html_url, id (number|string), important_dates, location_address, location_name, lock_info, parent_event_id, rrule, series_uuid, start_at, submission_types, title, type, updated_at, url, workflow_state`. `id` is a string for assignment entries, of the form `assignment_N`.
  - `/api/v1/users/self/profile` returned 200. It includes a `calendar` key that holds a secret-looking value, which was not recorded.
- **Courses list (OBS).** `/api/v1/courses?per_page=100` returned 63 entries.
  - **14 of them are stubs** with only `id` and `access_restricted_by_date`.
  - The list also contains many non-academic "courses": compliance trainings, career prep, orientation and residence-hall courses. Their terms are "Default Term", "Ongoing" or "Supplemental", and several have tens of thousands of students.
  - Real classes have term names like "Fall 2026-2027", and `course_code` follows the pattern `TERM DEPT NUM SEC` (for example `FA26 XXX 999 999`).

---

## 3) Per-course sections

Course ids are 6-digit integers, and user and topic ids are 6–8-digit integers. Tab lists from the menu and from `/tabs` matched in every course checked (C1–C3). INF: `/tabs` shows only visible tabs to a student, so it cannot reveal hidden ones.

### C1 — small upper-level actuarial lecture (about 20 students, 1 section, almost no tabs)
- **B1. Navigation.** OBS: Home, Modules, Grades, Announcements, Zoom, Piazza, Testing Center (RegisterBlast). The menu text for Grades has an unread-count number appended. Missing: Assignments, Syllabus, People, Files, Pages, Quizzes, Discussions. `/tabs` matches the menu.
- **B2. Home.** OBS: a custom front page (wiki). There is no Syllabus page: `/assignments/syllabus` silently redirects to the course home with status 200.
- **B3. Syllabus.** OBS: `syllabus_body` is empty. N/O: no module item is titled "syllabus". INF: the syllabus, if any, sits inside a front page or module page body.
- **B4. People.** OBS: the tab is absent, and `/courses/N/users` redirects to home. The users API with `enrollment_type[]=teacher&ta` returned 200 with 2 people and fields `id,name,created_at,sortable_name,short_name,pronouns` (no role). `?include[]=teachers` returned 200 with 1 teacher and fields `id,anonymous_id,display_name,avatar_image_url,html_url,pronouns`. Staff **can** be found without the People tab.
- **B5. Announcements** (main fields listed under D).
  - Count: 2, posted Sep–Nov, short, plain `<p>` only, 1 poster who is staff.
  - UI (OBS): avatar plus name link to `/courses/N/users/N` (class `css-…-view-link`), and an "Author" pill (`data-testid="pill-Author"`, class `css-…-pill__text`). The testids `author_name`, `author_avatar`, `student_context_card_trigger_container_author` and `discussion-topic-closed-for-comments` are present. There is no role badge (Teacher or TA).
  - The list page uses `data-testid="single-announcement-test-id"` and has no user links.
  - Both posts are locked with comments disabled.
- **B6. Assignments.** OBS: 18 assignments, 6 with no due date. Submission types: 12 `online_upload`, 6 `none`. 12 have both unlock and lock dates. No dates appear in titles and none have multiple dates. The Assignments tab is hidden, so the list is visible only through Modules and Grades.
- **Groups.** OBS: 4 groups, weights applied, adding up to 100. One group has `drop_lowest`.
- **B7. Grades.** OBS: the total is shown as a percentage and what-if scores are available. "Instructor has not posted this grade" appears. Enrollment `grades` fields: `html_url, current_grade(null), current_score(number), final_grade(null), final_score(number)`, so this course has no letter scheme. Submissions with comments: 10 of 18, and the comments are visible.
- **B8. Modules.** OBS: 16 modules, 15 named "Week …", and 15 item titles contain dates. Items: Assignment 12, Page 20. No prerequisites or unlock dates.
- **B9. Calendar.** OBS: 1 course event, with a location.
- **B10. Quizzes.** OBS: `/quizzes` returned 404 (disabled). INF: exams run through the Testing Center (RegisterBlast) tool, because that tab exists and there are no quiz assignments.
- **B11. Pages and files.** OBS: Pages returned 404 even though modules link 20 pages. Files returned 403.
- **B12. Sections.** OBS: 1 section.
- **B13. Other.** None.

### C2 — large CS lecture (about 250 students, lecture + discussion, link-heavy menu)
- **B1. Navigation.** OBS: 17 tabs. 9 are external or link tabs: "Course Syllabus", "Lecture Notes", "Labs and Quizzes", "Midterms and Projects", "Contacts and Office Hours", "Resources", plus Piazza, Top Hat, Gradescope, Zoom, Library and Testing Center (opens a new window). Internal tabs: Home, Announcements, Modules, Grades, People. Missing: Assignments, Syllabus, Files, Pages, Quizzes, Discussions.
- **B2. Home.** OBS: custom front page.
- **B3. Syllabus.** OBS: `syllabus_body` is about 100 characters with one link to a Canvas page. The Syllabus tab is hidden and the real syllabus is behind an external tab. N/O: the external contents were not opened.
- **B4. People.** OBS: the tab is present.
  - Columns: Profile Picture, Name, Section, Role, Administrative Links. Rows load 50 at a time (lazy) with row ids `user_N`.
  - Role filter counts: Student (~250), Principal Instructor (2), Auxiliary Instructor (6), TA (9), Grader (1).
  - A person can hold several roles. Each Section cell lists both a lecture and a discussion section.
  - API: teacher/ta users = 11, teachers include = 8.
- **B5. Announcements.** OBS:
  - Count: 76, posted Aug–Dec. 33 long, 35 medium, 8 short.
  - Markup: rich, including `table` (in 12 of the first 50), `h2/h3/h4`, `hr`, `code`, `pre`, `blockquote`, `img` (6 posts), `ul/ol`, `strong`, `em`.
  - Links: 21 posts link Google Docs and 5 link PDFs.
  - 20 are delayed posts, and 9 of those have `author:{}` and `user_name:null`. The UI for those shows no poster at all.
  - One post shows "| Last edited <date time>" in the UI, but the REST topic has only `created_at, delayed_post_at, posted_at, last_reply_at` (last_reply_at equals posted_at), so no edit time is available.
  - About 28 posts contain schedule-change words. All are locked with comments disabled. Posters: 2, all staff.
- **B6. Assignments.** OBS: 59 assignments, 7 with no due date.
  - Submission types: 34 `external_tool` (Turnitin-Gradescope LTI 10, Turnitin LTI 14, zyBooks 10), 9 classic `online_quiz`, 11 `none`, 5 text.
  - There are no multiple dates. The midterm's API due time agrees with the dashboard (see A2).
  - Groups: 8, with weights applied and adding up to 100. Rules include `drop_lowest+never_drop`.
- **B7. Grades.** OBS: percentage total, weights table shown, what-if available, 3 grades not posted (`pending_review`). No submission comments.
- **B8. Modules.** OBS: 12 modules with no dates in names. Items: Assignment 31, Page 11, Quiz 9.
- **B9. Calendar.** OBS: 0 course events.
- **B10. Quizzes.** OBS: classic quizzes exist as assignments, but `/quizzes` returned 404 (tab hidden).
- **B11. Pages and files.** OBS: Pages returned 404 and Files returned 403.
- **B12. Sections.** OBS: 2 sections (lecture plus discussion), and I hold 2 enrollments. Section names follow `DEPT NUM SEC:XNNN`.
- **B13. Other.** OBS: the Testing Center tab opens in a new window.

### C3 — mid-size CS elective (about 180 students, near-empty Canvas, external course site)
- **B1. Navigation.** OBS: Home, Announcements, Assignments, Grades, People, Quizzes, Testing Center.
- **B2. Home.** OBS: Modules (`default_view: modules`), containing **1 module with 1 ExternalUrl** to a department-hosted course site.
- **B3. Syllabus.** OBS: empty, and no Syllabus tab. INF: the syllabus and schedule live on the external site.
- **B4. People.** OBS: role filter shows Student (~180), Teacher (5), Principal Instructor (2), Auxiliary Instructor (5), Staff (1), TA (1). The API returned 8 teacher/ta users and 7 teachers. The counts don't reconcile and the reason is unknown (multi-role people are likely).
- **B5. Announcements.** OBS: 1 long post from Nov, by staff, using `div/ul/li/strong`.
- **B6. Assignments.** OBS: 73 assignments, **27 with no due date**. 70 have submission type `none` (in-class or paper) and 3 are `online_quiz`. 4 are omitted from the final grade.
  - INF: the final exam is modeled as an assignment whose due time is the exam end time.
  - Groups: 10. **Weights add up to 82**, with weights applied.
- **B7. Grades.** OBS: percentage total, weights table shown, what-if available, comments on 5 submissions.
- **B8. Modules.** OBS: see B2.
- **B9. Calendar.** OBS: 0 events.
- **B10. Quizzes.** OBS: `/quizzes` returned 200 with 3 items, all `graded_survey` with due dates.
- **B11. Pages and files.** OBS: Pages returned 404 and Files returned 403.
- **B12. Sections.** OBS: 1 section.
- **B13. Other.** None.

### C4 — large gen-ed science lecture (about 450 students, full-featured, proctored quizzes)
- **B1. Navigation.** OBS: Home, Announcements, Syllabus, Modules, Discussions, Assignments, Quizzes, Grades, People, plus external tools: Course Analytics, NameCoach Roster, Library, Honorlock, Top Hat, Zoom, Course Evaluations. Missing: Files, Pages.
- **B2. Home.** OBS: custom front page. The Syllabus page has **no** Course Summary table.
- **B3. Syllabus.** OBS: the body is about 180 characters with one link to a Canvas file. INF: the full syllabus is a PDF. Modules include 1 "syllabus" item, 3 "schedule" items and 2 "exam" items.
- **B4. People.** OBS: role filter shows Student (~450), Teacher (1), Principal Instructor (2), Staff (1), Instructional Designer (2), TA (2), Grader (5). The API returned 13 teacher/ta users and 6 teachers.
- **B5. Announcements.** OBS: 34 posts, Aug–Dec. 3 posters, all staff. 7 delayed, all with a poster. 7 contain images, 1 links a Google Doc and 1 embeds video. About 7 contain schedule-change words. All are locked. Lengths are mostly medium.
- **B6. Assignments.** OBS: 47 assignments, all with due dates. Types: 14 graded discussions (`discussion_topic`), 8 classic quizzes, 14 text, 12 upload, 1 URL.
  - All have unlock or lock dates. The UI labels them "Available until", "Not available until", "Closed" and "Show By".
  - Groups: 7, with **nonzero weights but `apply_assignment_group_weights: false`**.
- **B7. Grades.** OBS: total shown as a percentage plus points earned and possible (unweighted). What-if available. The API has `current_grade` as a string, so a letter scheme is on. Comments on 17 submissions.
- **B8. Modules.** OBS: 19 modules, 12 with `unlock_at`, 1 locked. Items: Page 190, Assignment 25, Discussion 16, Quiz 8, SubHeader 32.
- **B9. Calendar.** OBS: **53 events**: 28 office hours (Zoom) and 25 all-day "… due" events that repeat discussion deadlines.
- **B10. Quizzes.** OBS: classic quizzes. `/quizzes` returned 200 with 8 graded and 1 practice. Exam proctoring is through Honorlock (from the tab and titles).
- **B11. Pages and files.** OBS: Pages returned 404 even though modules list 190 Page items. Files returned 403.
- **B12. Sections.** OBS: 1 section.
- **B13. Other.** Discussion due dates are duplicated as calendar events (see B9).

### C5 — small math course (about 40 students, PDF-driven)
- **B1. Navigation.** OBS: Home, Announcements, Assignments, Syllabus, Testing Center, Piazza, Grades, Modules, Pages, Files, Gradescope, People.
- **B2. Home.** OBS: custom front page. The Syllabus page **has a Course Summary** (heading "Course Summary:", table `#syllabus`, about 17 rows).
- **B3. Syllabus.** OBS: the body is about 60 characters with one file link. INF: the syllabus is a PDF.
- **B4. People.** OBS: Student (~40) and Principal Instructor (2). The API returned 2.
- **B5. Announcements.** OBS: 2 posts, Aug–Oct, 1 poster who is staff.
- **B6. Assignments.** OBS: 16 assignments, 6 with no due date, 2 via Gradescope LTI. Groups: 6, weights applied and adding up to 100.
- **B7. Grades.** OBS: percentage total, weights table shown, what-if available. Letter grade available in the API.
- **B8. Modules.** OBS: 2 modules containing 50 File items.
- **B9. Calendar.** OBS: 0 events.
- **B10. Quizzes.** OBS: `/quizzes` returned 404.
- **B11. Pages and files.** OBS: Pages returned 200 with 3 pages, 1 titled like schedule or exam. Files returned 200 with 91 files (86 PDF), 14 with schedule- or exam-style names and 1 syllabus.
- **B12. Sections.** OBS: 1 section.
- **B13. Other.** None.

### C6 — very small music course (about 10 students, nothing graded in Canvas)
- **B1. Navigation.** OBS: Home, Announcements, Discussions, Grades, People, Files, Syllabus, Modules, Collaborations, plus external tools: Chat, Top Hat, Course Analytics, NameCoach, Kaltura, Zoom, Parchment Badges, Library, Gradescope.
- **B2. Home.** OBS: the **Syllabus page** (`default_view: syllabus`) with a Course Summary that is essentially empty.
- **B3. Syllabus.** OBS: the body is about 100 characters with 2 file links.
- **B4. People.** OBS: Student (~10) and Principal Instructor (1).
- **B5. Announcements.** OBS: 1 post, with `author:{}`, `user_name:null` and `posted_at:null`. It has a `created_at`, and the UI shows no poster. It embeds video.
- **B6. Assignments.** OBS: 0. Groups: 1.
- **B7. Grades.** OBS: total shows "N/A", and the API grade fields are all null.
- **B8. Modules.** OBS: 2 modules with 1 file.
- **B9. Calendar.** OBS: 0 events.
- **B10. Quizzes.** OBS: `/quizzes` returned 404.
- **B11. Pages and files.** OBS: Pages returned 404. Files returned 200 with 4 files.
- **B12. Sections.** OBS: 1 section.
- **B13. Other.** INF: all coursework happens outside Canvas (Gradescope, Top Hat or in person).

### Past courses (lighter survey: navigation, syllabus, announcements)

Teacher/TA users endpoint: **403** in P1 and P2. Not tried in P3–P8. `include[]=teachers` returned 200 everywhere. `syllabus_body` was **empty in all 8** (confirmed empty in the UI for P5, which still shows a Course Summary).

| Alias | Kind | Home | Notable tabs | Announcements (n, span, posters) | Notable |
|---|---|---|---|---|---|
| P1 | intro science lecture, SP26 | wiki | Modules, Assignments, Quizzes, Discussions, Gradescope, Top Hat, anonymous-feedback tool; no Syllabus | 3, Mar–May, 1 | all 3 delayed |
| P2 | actuarial lecture, SP26 | wiki | minimal set like C1 (Modules, Announcements, Grades, Piazza, Zoom, Testing Center) | 5, Jan–Apr, 1 | short; 1 video |
| P3 | large English gen-ed, SP26 | modules | full set incl. Syllabus, Pages, Files, Collaborations | 14, Jan–May, 2 | 1 post with empty poster and null `posted_at`; 2 sections |
| P4 | large biochem lecture, FA25 | wiki | Modules, Grades, Piazza, Gradescope | 6, Sep–Dec, 1 | all 6 delayed; **3 with empty poster** |
| P5 | large CS lecture, FA25 | modules | Assignments, Syllabus (empty body plus Course Summary), Files, Quizzes, Top Hat, Piazza | 9, Sep–Dec, 4 | 1 post by someone not in the teachers list (INF: a TA) |
| P6 | large econ lecture, FA24 | wiki | Modules, Discussions, Quizzes, publisher tool (LaunchPad) | 57, Aug–Dec, 3 | **8 section-specific**; 6 delayed; 3 with attachments; 5 link PDFs; **1 image-only**; 3 video; 2 sections |
| P7 | small comm-arts section, FA23 | modules | full set incl. Syllabus | 9, Sep–Dec, 2 | **both posters not in the teachers list** (INF: TA-run section) |
| P8 | large math lecture, FA23 | modules | full set incl. Syllabus, Piazza | 24, Sep–Dec, 2 | tables in bodies; 2 section-specific; 1 Google Doc |

**Prompt-injection check (all courses).** OBS: no text addressed to an AI agent was found. Keyword hits were ordinary policy text aimed at students: 3 in C4 (warnings against ChatGPT or AI narration), 1 in P6 (a note about a publisher's AI tutor) and 1 in C3 (an ad for another course about "AI agents").

**B5g (optional test sentences).** Skipped. Copying third-party text exactly with reliable redaction was not something I could guarantee, and the brief said to skip if unsure.

---

## 4) API availability (C)

| Endpoint | C1 | C2 | C3 | C4 | C5 | C6 | Past |
|---|---|---|---|---|---|---|---|
| courses list | 200 (global) | | | | | | |
| tabs | 200 | 200 | 200 | 200 | 200 | 200 | 200 (8/8) |
| users teacher+ta | 200 | 200 | 200 | 200 | 200 | 200 | **403** (P1,P2); not tried P3–P8 |
| course ?include[]=teachers | 200 | 200 | 200 | 200 | 200 | 200 | 200 (8/8) |
| announcements | 200 | 200 | 200 | 200 | 200 | 200 | 200 (8/8) |
| discussion_topics?only_announcements | 200 | 200 | 200 | 200 | not tried | not tried | not tried |
| assignments | 200 | 200 | 200 | 200 | 200 | 200 (empty) | not tried |
| assignment_groups | 200 | 200 | 200 | 200 | 200 | 200 | not tried |
| enrollments?user_id=self | 200 | 200 | 200 | 200 | 200 | 200 | not tried |
| students/submissions+comments | 200 | 200 | 200 | 200 | 200 | 200 (empty) | not tried |
| modules | 200 | 200 | 200 | 200 | 200 | 200 | not tried |
| pages | **404** | **404** | **404** | **404** | 200 | **404** | not tried |
| files | **403** | **403** | **403** | **403** | 200 | 200 | not tried |
| calendar_events (course) | 200 | 200 (empty) | 200 (empty) | 200 | 200 (empty) | 200 (empty) | not tried |
| quizzes | **404** | **404** | 200 | 200 | **404** | **404** | not tried |
| users/self/todo, upcoming_events, profile | 200 (global) | | | | | | |

**Notes on the table**
- Each 404 says "That page has been disabled for this course". Each 403 says "user not authorized". **Pages and Files return 200 only when their tab is visible.** Quizzes returns 200 only when the Quizzes tab is visible. (OBS)
- Pagination (OBS):
  - `per_page=100` worked: 76 announcements and 73 assignments in one response.
  - With `per_page=50`, `page=2` returned the remainder.
  - Without `per_page` the default page size was 10.
- N/O: the `Link` header and any `x-rate-limit-remaining` or `x-request-cost` headers. Responses were loaded as pages, and the network reader shows only method and status, not headers.
- No 429 or rate-limit message appeared over about 200 requests at roughly 1 per second or slower.
- Every request worked with the session cookie alone and no extra header. Canvas prefixes each JSON body with `while(1);`, which must be stripped before parsing. (OBS)

**Field names (OBS)**
- **Announcement**: `id, title, message, html_url, url, posted_at, delayed_post_at, created_at, last_reply_at, lock_at, todo_date, author{id, anonymous_id, display_name, avatar_image_url, html_url, pronouns}, user_name, attachments[], is_section_specific, published, locked, comments_disabled, pinned, read_state, unread_count, subscribed, discussion_type, discussion_subentry_count, permissions, lock_info, lock_explanation, locked_for_user, context_code` and about 20 more flags.
  - **Not present:** `updated_at`, any edited field, email, role, section ids.
  - The `discussion_topics` variant has the same fields minus `context_code`.
  - The author URL has the pattern `/courses/N/users/N`.
- **Teacher/TA user**: `id, name, created_at, sortable_name, short_name, pronouns`. There is **no role field**, so to tell teachers from TAs you have to query each enrollment type separately.
- **Assignment**: the standard long set, including `due_at, lock_at, unlock_at, all_dates[{due_at, unlock_at, lock_at, title, base, availability_status}], submission{…, cached_due_date, late, missing, posted_at, …}, external_tool_tag_attributes, is_quiz_assignment, quiz_id, omit_from_final_grade, important_dates, updated_at`.
- **Assignment group**: `id, name, position, group_weight, rules, assignments, sis_source_id, integration_data, any_assignment_in_closed_grading_period`.
- **Enrollment grades**: `html_url, current_grade, current_score, final_grade, final_score`.
- **Submission comment**: `id, author_id, author_name, created_at, edited_at, attempt, avatar_path, comment, author`.
- **Module**: `id, position, name, unlock_at, require_sequential_progress, requirement_type, publish_final_grade, prerequisite_module_ids, state, completed_at, items_count, items_url, items[]`.
- **Module item**: `id, position, title, indent, quiz_lti, type, module_id, html_url, page_url, publish_at, url, content_id` (plus `external_url` on ExternalUrl items).
- **Calendar event**: `id, title, start_at, end_at, all_day, all_day_date, description, location_name, location_address, series_uuid, rrule, context_code, context_name, html_url, important_dates, created_at, updated_at, …`.

---

## 5) Comparison and variance (D)

### D1. Features by course

| Feature | C1 | C2 | C3 | C4 | C5 | C6 |
|---|---|---|---|---|---|---|
| Assignments tab | – | – | ✓ | ✓ | ✓ | – |
| Syllabus tab | – | – (external link instead) | – | ✓ | ✓ | ✓ (home) |
| People tab | – | ✓ | ✓ | ✓ | ✓ | ✓ |
| Pages API usable | – | – | – | – | ✓ | – |
| Files API usable | – | – | – | – | ✓ | ✓ |
| Quizzes API usable | – | – | ✓ | ✓ | – | – |
| Syllabus body has real content | – | – | – | – | – | – |
| Course Summary on the Syllabus page | n/a | n/a | n/a | – | ✓ | ✓ |
| Weights applied | ✓ | ✓ | ✓ (add up to 82) | ✗ (weights set but not applied) | ✓ | n/a |
| Letter grade in API | – | – | – | ✓ | ✓ | – |
| Modules organized by week | ✓ | – | – | – | – | – |
| Course calendar events | 1 | 0 | 0 | 53 | 0 | 0 |
| Delayed announcements | – | ✓ | – | ✓ | – | – |
| Empty-poster announcements | – | ✓ | – | – | – | ✓ |
| Gradescope used | – | ✓ | – | – | ✓ | tab only |

**Same in every course (OBS):**
- Home, Announcements and Grades tabs.
- Time zone America/Chicago.
- `/tabs`, announcements, assignments, modules and enrollments APIs all return 200.
- The People page layout: 5 columns and the same role filter list.
- The announcement page React structure and its `data-testid` names.
- Course nav id `#section-tabs`.
- A RegisterBlast, Zoom or Library tool in most courses.

**Varies:** everything else in the table above.

### D2. Variants, ranked by how badly they would break an app that assumes the common case
1. **Empty poster** (`author:{}`, `user_name:null`): C2, C6, P3, P4. This breaks any code that assumes `author.id` exists.
2. **Hidden tabs disable endpoints** (Pages 5 of 6, Files 4 of 6, Quizzes 4 of 6 courses): you get 404/403 even though the content is linked from Modules.
3. **Real schedule outside Canvas**: C3 (1 external URL), C6 (nothing in Canvas), C2 (9 external tabs). See D4.
4. **Group weights untrustworthy**: C4 has weights set but not applied, and C3's add up to 82.
5. **Announcements default window**: without `start_date` you silently get only the last few days.
6. **Calendar events that repeat due dates** (C4, 25 of them).
7. **No-due-date assignments**: 0 to 27 per course (C3 is the worst, with 27).
8. **Section-specific announcements**: P6 (8) and P8 (2) only.
9. **Rich bodies** with tables, headings and code (C2, P8) compared with plain `<p>` bodies (C1).
10. **Concluded courses**: the users endpoint returns 403 and `syllabus_body` is empty.

### D3. Institution-level settings compared with instructor choices
- **Institution (INF, because they are identical everywhere):** the time zone; the custom role catalog (Principal/Auxiliary Instructor, Grader, Instructional Designer, Staff, Course Coordinator and others); the set of LTI tools available (RegisterBlast, Honorlock, NameCoach, Kaltura, Parchment, Library Resources, Course Evaluations, Gradescope, Top Hat, Zoom, Piazza); the classic list dashboard; and the People page's columns.
- **Instructor (INF, because they vary):** which tabs are visible (which in turn gates the API); the home view (wiki, modules or syllabus); where the syllabus lives; whether weights are applied; whether a letter grading scheme is used; delayed posting; announcement formatting; whether Modules are organized by week; whether calendar events are used; and which external platforms are used.

### D4. Where the real dates live when they are not in Canvas (INF from tabs, module items and file names)

| Source | Courses | Evidence |
|---|---|---|
| External course site | C3, C2 | C3: 1 ExternalUrl module item. C2: external tabs such as "Midterms and Projects" |
| Gradescope | C2, C5 (and C6 by tab) | LTI assignments and Gradescope tabs |
| zyBooks / Turnitin | C2 | LTI assignments |
| PDFs in Files | C5, C4 | 14 schedule- or exam-named PDFs in C5; the syllabus is a file link in C4, C5 and C6 |
| Google Docs linked from announcements | C2 (21 posts), C4 (1), P8 (1) | links in announcement bodies |
| Testing Center (RegisterBlast) for exams | C1, C2, C3, C5 | tab present |
| Piazza / Top Hat | C1, C2, C5 / C2, C4, C6 | tabs present |

Courses affected: **6 of 6** current courses rely on at least one non-Canvas source for some dates. **3 of 6** (C2, C3, C6) put the core schedule mainly outside Canvas.

### D5. What makes "who posted, and are they staff?" hard to answer
- The `author` object can be empty and `user_name` null (4 courses), and the UI then shows nothing.
- The author object has no role. The only UI cue is an "Author" pill, which means "the person who posted this topic", not "staff". (OBS)
- The teacher/TA endpoint has no role field and returns 403 for concluded courses. In P5 and P7 there are posters not in the teachers list, and TAs can't be confirmed.
- Custom roles (Grader, Instructional Designer, Staff, Auxiliary Instructor) may not all map to `teacher` or `ta`, and the counts didn't reconcile in C2 and C3.
- If People is hidden (C1), only the API path works.
- Author links have the form `/courses/N/users/N`. Stable selectors exist (`data-testid="author_name"`, `pill-Author`), but the link class is a generated `css-…` name.

### D6. What makes "a date changed" hard to detect
- Announcements have no edit timestamp in the API, even though the UI shows "Last edited". Body hashing is required.
- Delayed posts change visibility over time, and `posted_at` can be null (C6, P3).
- Dates sit inside images (posts with `<img>`: C2 6, C4 7, P6 1 image-only), PDFs, Google Docs and embedded video.
- Due dates change silently. N/O: no change history is visible to students. Assignment `updated_at` exists but can't be attributed to a date change.
- C4's calendar events repeat due dates and could drift apart from them.
- Delayed or unlocking module items (12 modules in C4 have `unlock_at`) appear later.

---

## 6) Things I could not check, and why
- **Link and rate-limit headers.** Responses were loaded as pages and the network reader shows only method and status.
- **How "Multiple Dates" appears.** No current course has per-section due dates.
- **Pinned, Studio/email-originated and section-specific announcements in current courses.** None exist. Section-specific ones were seen only in P6 and P8 through the API, and their UI was not opened.
- **Whether old announcement text is retrievable after an edit.** No REST field or UI history was found.
- **Contents of external tabs and sites** (Gradescope, Piazza, course websites). Not opened, being out of scope for Canvas structure.
- **New Quizzes.** None exist (`newQuiz` = 0 everywhere), so all quizzes seen were classic.
- **For P3–P8:** the users endpoint, assignments and modules were not tried (light survey).
- **C5 and C6:** the discussion_topics variant was not tried. The announcements API worked for both.
- **The largest working `per_page`** above 100 was not tested.

