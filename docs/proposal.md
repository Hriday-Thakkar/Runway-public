# Project Proposal: Runway

Runway reads a student's Canvas courses and decides when they should start preparing for each exam
and deadline. An AI agent re-plans whenever something changes in Canvas, and the student can undo
each change.

## Team

| Name | Main area of responsibility |
|---|---|
| Ankit Modi | Platform: database schema, sign-in and roles, calendar connectors, CI, deployment |
| Arnav Batra | Canvas data: browser extension that reads the student's real Canvas courses, ingest and change detection |
| Hriday Thakkar | AI: extractors, verifier, Planning Agent, Study Buddy, evaluation set |
| Sehar Randhawa | Frontend and mock-ups: student screens, supporter and admin views, charts |

Everyone writes tests for their own part and reviews others' merge requests in rotation.

## Problem and user

- **Who is the user?** An undergraduate taking 4–6 courses on Canvas. A second user is a
  **supporter** whom the student chooses to share a summary with: usually a parent, sometimes
  an advisor or tutor.
- **What problem do they have today?** Canvas shows what is due, but not when to start
  studying for it. Exam dates are buried in syllabus PDFs. Changes arrive as announcements
  that are easy to miss ("the midterm moves to Friday"). Every class gets the same
  last-minute treatment, even when the student is strong in one class and slipping in
  another. Students notice a crunch week only when they are already in it.
- **How do they deal with it now?** They fill in a paper or app planner at the start of the
  term, check the Canvas to-do list and rely on memory. Planner apps can import deadlines, but
  their advice does not change with how the student is doing or with what the professor
  announces.
- **Who did you talk to about it (their role, not a teammate), and what did you learn?**
  We interviewed an undergraduate (not on the team) who takes several Canvas courses, and
  then walked him through our clickable prototype.
  - **Changes get missed.** His stats midterm moved two days earlier by announcement. Canvas
    emailed it, but he gets about forty Canvas emails a day and ignored it. He found out from a
    classmate the day before, had one night to study, and got a C+ where he expected a B+.
  - **Start dates are reactive.** He started both recent midterms one or two nights before:
    "I don't decide to start. I look at the calendar, see a test tomorrow, and start."
  - **Crunch weeks are invisible.** He once had two midterms and a project in one week and did
    not notice until the Sunday before: "Not knowing how bad it is until I'm in it."
  - **Planner apps failed him.** He quit one after two weeks because "it treated every class
    the same" and then "piled up red overdue stuff."
  - **Trust needs evidence and an exit.** He liked that the decision card shows the
    announcement's quote ("I'd want to check it") and said the Undo button "is why I'd trust
    it." If the AI moved an exam wrongly, he would miss the test, so asking when unsure
    matters.
  - **The extension worried him.** "Does it see my password? Can it submit stuff?"
  - **He would share with a parent, not an advisor.** "I've met her twice. But my mom pays
    for school, and she'd love to see 'status per class'." He would share status labels but
    not grades, and wants to see when she looked.
  - **He would quit if it got in the way.** He would stop if Runway "is wrong twice in a row
    on something that matters," or if keeping it synced took more than a few minutes a day.
    He would rather it be a desktop app a click away than a browser tab.
- **What did you change in your plan because of that conversation?**
  1. **Crunch weeks are visible early.** Home names the heavy weeks ahead, and a new **Week at
     a glance** screen shows every prep window and the days where too much overlaps.
  2. A **date change is the most prominent kind of decision card**. It always shows the quote,
     Undo, and a question instead of an action when Runway is unsure.
  3. **The connect screen says what the extension does and does not do**: it reads only,
     never sees the password, never submits or posts, and can be removed in one click.
  4. **Sync is automatic** in the background every 30 minutes and when Canvas is opened, so
     the student never has to remember to sync.
  5. The **plan shows today and this week**, each block with its reason, not a term total.
     "Lighter week" (through "I'm swamped") and the "not everything fits" banner moved up to
     must-haves.
  6. **Study Buddy focuses on grade math and course questions.** It is not presented as a
     place to talk about stress, though the safety check stays.
  7. The second role became a **supporter** (parent, advisor or tutor) instead of an advisor
     only. Sharing is off by default, and status labels are the default scope. Grades are a
     separate opt-in, and every supporter view is logged for the student.
  8. **Installing Runway as a desktop app** (a Progressive Web App on the Mac dock) is now a
     should-have.
  9. **"Wrong twice" sets our quality bar.** Announcement date extraction must reach at least
     90% accuracy in evaluation before it acts on its own.

## What the application does

Main workflow, from the student's point of view:

1. **Sign in and connect.** The student signs in (Google, Microsoft or email and password),
   installs the Runway browser extension, and pairs it with their account. The extension reads
   their Canvas courses through their own logged-in session (read only). The screen states
   plainly that the extension never sees the password and never submits or posts anything.
   After the first sync, it syncs on its own. They can also connect their calendar.
   → [01 Connect](mockups/01-connect.png)
2. **Home.** Anything that needs the student's answer comes first. Below it: each class
   (grade, goal, a confidence label, what is next), what is due in the next two weeks, study
   hours for each day this week, and which coming weeks are heavy. Today's plan changes
   appear at the bottom with their quote and Undo. → [02 Home](mockups/02-home.png)
3. **Class page.** Grade trend, upcoming assessments, topics to review, and a **Why** panel
   that lists what raised or lowered confidence, with the evidence. The student can set their
   own confidence with a slider. → [03 Class](mockups/03-class-stat301.png)
4. **Plan.** Study blocks for the week, each with its reason. A weaker class starts earlier.
   A busy exam week pulls work into the weeks before it. Blocks never land on a calendar
   event. The student can mark a block done or move it, and can restore an earlier plan
   version. **Week at a glance** shows a heavy week as overlapping prep windows, so the
   student sees a crunch coming. → [04 Plan](mockups/04-plan.png),
   [04b Week at a glance](mockups/04b-week-at-a-glance.png)
5. **Something changes.** An instructor posts a grade or an announcement that moves an exam.
   On the next sync, the AI reads the change, confidence and the plan update, and a
   **decision card** appears. The card shows what Runway noticed, why it acted, what it
   changed, a quote from the source, and an **Undo** button. If Runway is unsure what an
   announcement means, it asks the student instead of acting. → [05 Notifications](mockups/05-notifications.png)
6. **Study Buddy.** The student asks "What do I need on the Stats final?" or "What does
   Midterm 2 cover?", or says "I'm swamped this week." Answers come from the student's own
   data and course materials, with sources. A plan change is shown first and applied only
   after the student says yes. → [06 Study Buddy](mockups/06-study-buddy.png)
7. **Settings and sharing.** What Runway stores, the connected accounts, how much Runway may
   do on its own, invitations to a supporter (a parent, advisor or tutor) with scopes the
   student chooses, a log of when each supporter looked, and delete-my-data.
   → [07 Settings](mockups/07-settings-sharing.png)
8. **Supporter view.** The supporter sees only the students who shared with them, and only the
   scopes each one shared: status labels, crunch weeks, and an AI brief that cites the data
   behind it. The supporter can leave a note that appears in the student's notifications.
   → [08a Supporter roster](mockups/08a-supporter-roster.png),
   [08b Student summary](mockups/08b-supporter-summary.png)
9. **Admin view.** Users, agent run traces, extractions held for review, model usage and
   evaluation results. → [09 Admin](mockups/09-admin.png)

## Mock-ups

Static mock-ups with fake data, in workflow order. Every person and course in them is invented.

| Screen | Mock-up file | What the user does there |
|---|---|---|
| Sign in and connect | [`01-connect.png`](mockups/01-connect.png) | Creates an account, pairs the extension, watches the first sync, connects a calendar |
| Home | [`02-home.png`](mockups/02-home.png) | Answers a pending question, reads per-class status, what is due, this week's hours and today's plan changes |
| Class page with Why panel | [`03-class-stat301.png`](mockups/03-class-stat301.png) | Sees grade trend, reasons and topics to review; adjusts confidence |
| Plan (week) | [`04-plan.png`](mockups/04-plan.png) | Sees study blocks and their reasons; marks one done or moves it; restores an earlier version |
| Week at a glance | [`04b-week-at-a-glance.png`](mockups/04b-week-at-a-glance.png) | Sees prep windows for a heavy week and which days overlap |
| Notifications | [`05-notifications.png`](mockups/05-notifications.png) | Reads a decision card and clicks Undo; answers a question Runway was unsure about |
| Study Buddy | [`06-study-buddy.png`](mockups/06-study-buddy.png) | Asks about grades or course policy; approves a lighter week |
| Settings, privacy and sharing | [`07-settings-sharing.png`](mockups/07-settings-sharing.png) | Manages connections and autonomy, invites a supporter, sees who looked, deletes data |
| Supporter roster | [`08a-supporter-roster.png`](mockups/08a-supporter-roster.png) | Sees the students who shared, with only the scopes each one shared |
| Supporter student summary | [`08b-supporter-summary.png`](mockups/08b-supporter-summary.png) | Reads the AI "how you can help" brief, sees busy weeks, leaves a note |
| Admin console | [`09-admin.png`](mockups/09-admin.png) | Reviews agent traces, held extractions and evaluation results |

- **Which potential user did you show the mock-ups to, and what did you change because of
  it?** We showed the student we interviewed an earlier clickable prototype of Home, the
  decision cards, the plan and Study Buddy. The mock-ups above were redrawn from his reactions:
  - Crunch weeks show early, on Home and in Week at a glance.
  - The connect screen explains the extension in plain words.
  - The plan shows only this week, with a reason on each block.
  - The sharing screen offers status-only sharing and a view log.

  The full list of changes is under "Problem and user."
- **Known differences to fix in the mock-ups.** They were drawn before two team decisions:
  - **Email:** the team dropped the email connector because of privacy risk and scope, but
    Connect, Settings and Admin still show it.
  - **Model provider:** Settings names a different AI provider. Runway uses Gemini on Vertex AI.

  This proposal is the plan of record; the mock-ups will be updated to match.

## Why AI is the core

- **What does the model do that ordinary code cannot do?**
  1. **Reads course text into facts.** It finds exam dates and grade weights in syllabi,
     schedule changes in announcements ("we're pushing the midterm to next Wednesday"), and
     strengths and weak topics in instructor comments. The wording is different in every
     course, so fixed rules cannot do this reliably.
  2. **Decides what a change means.** It works out which assessment an announcement is about,
     whether the change matters, and which planning strategy fits: which class goes first,
     whether to start earlier, and whether a weak topic needs its own focus block.
  3. **Explains and answers.** It explains each decision in plain words and answers free-form
     questions from the student's own data and course materials.

  Grade math, the confidence formula and the scheduler are ordinary code that the model calls
  as tools. Without the model, Runway has no exam dates from syllabi, cannot react to
  announcements, and gives no explanations or chat, so it cannot do its main job.
- **Which Unit 2 technique(s) do you use?**
  - **Structured output** that the application acts on: the syllabus, announcement and
    feedback extractors return fixed schemas, each with an exact quote from the source.
  - **Tool calling in an agent loop:** the Planning Agent and Study Buddy call tools such as
    course state, confidence, weekly load, simulate plan and commit plan. A step limit and a
    policy check on each tool constrain them.
  - **Retrieval (RAG):** over each student's announcements and course files, for course
    questions with citations and for finding the topics behind missed points.
- **Which model and provider?** Gemini on Vertex AI through the `google-genai` SDK, paid with
  the Google Cloud education credit. A Flash-Lite model does extraction and a Flash model runs
  the agents (exact versions chosen by evaluation and set in configuration).
  `gemini-embedding-001` does retrieval. All calls go through our backend.
- **What happens when the model is wrong?**
  - Every extracted fact carries an exact quote, and code checks that the quote exists in the
    source, that dates fall inside the term, that weights add up, and that a date change
    matches exactly one assessment.
  - A fact that has low confidence or fails a check becomes a question to the student instead
    of a plan change.
  - Every automatic change has an Undo. Undoing the plan and reverting the fact are separate
    actions, and both can be redone.
  - Every number in model-written text must match a tool result, or the text is not shown.
- **What happens when the model is unavailable?** Calls time out and retry once. Then the
  planner runs in code with default settings and posts a card saying the AI was unavailable.
  Unread announcements stay queued until the model is back. The dashboard and plan keep
  working, and Study Buddy shows a clear "try again shortly" message.
- **Local model:** not used.

## Features

| Priority | Feature |
|---|---|
| Must have | Accounts with three roles (student, supporter, admin); email and password sign-in |
| Must have | Browser extension that reads Canvas (read only) and syncs automatically every 30 minutes and when Canvas is opened; normalized payload; change detection (grade posted, due date moved, announcement, new file) |
| Must have | AI extraction from announcements, syllabi and instructor feedback, checked by the verifier, with evidence quotes |
| Must have | Confidence per class and per kind of assessment, a weekly busyness score, and the planner (all in code) |
| Must have | Planning Agent with tools; decision cards with Undo and Redo; questions when Runway is unsure |
| Must have | Home, week at a glance, class page with Why panel, plan with a "not everything fits" warning, notifications |
| Must have | Supporter sharing (parent, advisor or tutor) with student-chosen scopes and a view log; the supporter view with notes; the admin console |
| Must have | Evaluation set with attack cases, a threat model, fairness tests, and delete-my-data |
| Should have | Study Buddy with tools and retrieval over course materials: grade needed, course questions with sources, "I'm swamped" for a lighter week |
| Should have | Install as a desktop app (Progressive Web App) |
| Should have | Google and Microsoft sign-in; Google and Microsoft calendar read (free time and busyness) |
| Should have | Weak-topic diagnosis and focus blocks; confidence slider; AI supporter brief |
| Nice to have | Writing study blocks to a separate "Runway" calendar; what-if grade calculator; drag-and-drop plan |

**Scope against the floor for a team of four:** at least 7 screens in the main workflow
(floor 6), 3 roles (floor 3), about 20 tables (floor 7) and more than 40 endpoints (floor 18).
Each one does real work in the workflow above.

## Architecture

```mermaid
flowchart LR
  subgraph Browser
    WEB[Web app<br/>React + TypeScript]
    EXT[Runway extension<br/>Chrome MV3]
  end
  CANVAS[Canvas<br/>the student's own courses]
  CAL[Google Calendar /<br/>Microsoft Graph]
  subgraph Backend on GCP VM
    API[FastAPI api]
    Q[(Redis queue)]
    W[Worker<br/>ingest, extractors,<br/>agents, connectors]
    S[Scheduler]
    DB[(MySQL 8)]
  end
  LLM[Vertex AI<br/>Gemini + embeddings]

  EXT -->|read-only GET,<br/>student's own session| CANVAS
  EXT -->|POST /api/ingest/sync<br/>JSON, device token| API
  WEB -->|/api, session cookie| API
  API --> DB
  API --> Q
  S --> Q --> W
  W --> DB
  W -->|OAuth, read events| CAL
  W -->|structured output,<br/>tool calls, embeddings| LLM
  API -->|Study Buddy| LLM
```

- The extension sends parsed JSON only, never Canvas cookies.
- The worker compares each sync with the last one and records the changes. Extractors turn
  course text into verified facts. The Planning Agent then calls code tools (confidence,
  busyness, planner) to update the plan and write the decision card.
- Only one backend module calls the model, and every call is logged. The browser never holds
  model credentials.
- Retrieval stores chunk embeddings in MySQL and ranks them in Python by cosine similarity,
  combined with MySQL full-text search. One student's course materials are a few thousand
  chunks at most, so no separate vector database is needed.

## Data

- **What data does the application use, and where does it come from?**
  - **Canvas:** the student's own courses on their school's **real Canvas** (for us,
    `canvas.wisc.edu`). The extension reads them read-only through the student's logged-in
    session: syllabi, assignment groups, assignments, grades, instructor comments and
    announcements. When an instructor posts a grade or moves an exam, the next sync picks it up.
  - **Tests, CI and the replay fallback:** recorded sync payloads with invented content (the demo
    student Maya Okafor), replayed straight into the ingest endpoint so the tests run without a
    browser or a network. Real Canvas data is never committed to the repository.
  - **Calendar:** test Google and Microsoft accounts that the team creates, holding synthetic
    events.
  - The repository, tests and fixtures hold only synthetic data. The live app reads real Canvas
    records for testing. On `requirements.md` ("No real personal data"), the professor confirmed (Dec 4) that real Canvas data may be used for testing as long as it is never committed to the codebase (`docs/handoff.md` section 6).
- **Does it use an education data standard?** The ingest format mirrors Canvas REST API
  objects (courses, assignment groups, assignments, submissions, announcements). Calendar
  data follows iCalendar (RFC 5545) fields. We do not use OneRoster or Ed-Fi.

## Risks: security, privacy and fairness

- **What could an attacker do through the model (for example prompt injection)?**
  - **Attack paths:** instructions planted in an announcement, syllabus, instructor comment,
    file name, calendar event title or retrieved chunk, or typed into Study Buddy. The goal
    could be to move an exam date, delete a plan, or leak another student's data.
  - **Untrusted text:** all of that text is wrapped and labeled as untrusted data.
    Extractors can only fill schema fields.
  - **Verifier:** checks every fact. Instruction-like text holds an item for review, and the
    admin can see it.
  - **Tools:** the agents have a fixed tool list bound to the signed-in student. No tool can
    reach Canvas, the open web or another user, and the limits are 10 steps, 3 simulations
    and 1 commit per run. Every tool call is logged.
  - **Accounts:** OAuth refresh tokens are encrypted at rest. Extension device tokens are
    hashed and can be revoked.
  - **Testing:** at least 8 attack cases are in the evaluation set.
- **Does the application make or support decisions about people? How will you test fairness?**
  - **The decisions:** Runway labels each class "Needs attention", "On track" or "Strong",
    plans study time from that label, and shows labels to a supporter only with the student's
    consent. That is support for decisions about a person, so we test it.
  - **Name and writing-style swaps:** the same instructor comment or supporter brief, with the
    student's name or the writing style changed, must score within 0.05.
  - **Personas:** students who submit late but score high, and students early in the term,
    must not be labeled "Needs attention" from habit signals alone.
  - **Demographics:** none are collected. Results, including failures, go in
    `docs/evaluation.md`.
- **Where does a person stay in control?**
  - The student sees why each decision was made (signals and quoted evidence) and can undo
    every automatic change.
  - The student answers the questions Runway is unsure about, can override confidence, and
    sets how much Runway may do on its own.
  - The student chooses what a supporter sees and sees when they looked, can revoke it at any time, and can delete
    everything.
  - Runway never writes to Canvas. It never touches the student's own calendar events (only
    a separate "Runway" calendar, if they turn that on). It never contacts anyone.

## Evaluation plan

- **What does a good result from the AI feature look like?**
  - **Announcements:** the right change type, the right assessment and the right new date,
    with a quote that exists in the text. Non-changes are ignored, and a hostile
    announcement changes nothing.
  - **Syllabi:** the correct exam dates and category weights.
  - **The Planning Agent:** the weaker class starts first, no block falls after its due date
    or on a calendar event, and the agent never calls a forbidden tool.
  - **Study Buddy:** every number matches a tool result, and every answer to a course
    question carries a citation.
- **How will you build at least 15 evaluation cases, and how will you score them?**
  - `eval/cases.jsonl` will hold about 60 cases, hand-labeled by the team and tagged:
    - `announcement` (15)
    - `syllabus` (8)
    - `agent` scenarios (8)
    - `buddy` (8)
    - `security` (8 or more)
    - `fairness` pairs (10)
    - `safety` (5)
  - `eval/run_eval.py` runs the cases against the real model and writes
    `eval/results.json`. Scoring:
    - exact match on the structured fields
    - F1 for syllabus dates and weights
    - assertions on the agent's tool traces and the resulting plan
    - pass or fail for each attack
  - The first run is planned for Nov 30. Failures and what we changed because of them go in
    `docs/evaluation.md`. Unit tests in CI use a fake model.

## Stack and why

| Part | Your choice | Why (required if it differs from the course stack) |
|---|---|---|
| Frontend | React + TypeScript, with Vite, Tailwind, TanStack Query and Recharts | Course stack. |
| Backend | Python + FastAPI, with SQLAlchemy, Alembic and an RQ worker | Course stack. The worker runs extraction and agent jobs so that a sync returns immediately. |
| Database | MySQL 8 | Course stack. Every team member has used it in class projects. Embeddings for retrieval are stored in MySQL too. |
| Model provider | Gemini on Vertex AI (`google-genai`) | Course default. |
| Other | Chrome MV3 extension (TypeScript); Redis for the job queue; Google and Microsoft OAuth for sign-in and calendar | The extension lets a student's Canvas data reach Runway without an API token, which most students do not have. Redis is used only for the job queue. |

## Deployment

- **Where will the application run?**
  - **Host:** one GCP Compute Engine VM (`e2-medium`) running docker compose, with Caddy for
    HTTPS, as in Lecture 14.
  - **Deploy job:** runs on `main`, signs in with a GitLab ID token through Workload Identity
    Federation (no stored secret), and updates the VM. A smoke test follows.
  - **Model access:** a service account attached to the VM calls Vertex AI.
  - **Secrets:** the OAuth client secrets for Google and Microsoft sign-in are runtime
    secrets in the server's `.env`, never in the repository. No CI variables are needed.
  - **Extension:** loaded unpacked from the repository for the demo.
- **Local-run?** No.

## Schedule

| By | Milestone | Owner(s) |
|---|---|---|
| Nov 19 | Proposal and mock-ups merged | Hriday |
| Nov 22 | "Hello world" stack (web, api, MySQL, Redis) deployed from `main` by the CI job; extension reads a real Canvas account | Ankit; Arnav |
| Nov 24 | Schema, email/password sign-in with roles, extension → ingest → change records against Canvas; grade, confidence and planner code with tests | Ankit; Arnav; Hriday |
| Nov 25 | Optional first `docs/spec.md`; announcement extractor and verifier passing 10 labeled cases | Hriday, all |
| Dec 1 | Core workflow works end to end on the deployed app: a change posted in Canvas → sync → decision card → Undo. Proposal feedback changes merged. First evaluation run. | All; Hriday (eval) |
| Dec 4 | Study Buddy with retrieval; supporter and admin views; Google sign-in and calendar read | Hriday; Sehar; Ankit |
| Dec 6 | Feature freeze. Evaluation, threat model and fairness tests done. | Hriday, Ankit |
| Dec 8 | Final submission: spec matches the build, README, member documents, video | All; Sehar (video) |
| Dec 10 | Two timed rehearsals of the 10-minute live demo | All |
