// Types for the API contract in docs/api-contract.md (v0): the vertical-slice screens.
// Keep this file and the contract in step: change both in the same merge request.

export type Iso = string // "2026-11-30T09:12:00-06:00", or "2026-12-15" for all-day dates

export type ClassKey = string // short per-student course key, e.g. "STAT"
export type ClassLabel = 'Strong' | 'On track' | 'Needs attention'
export type Band = 'Light' | 'Normal' | 'Heavy' | 'Crunch'
export type OverlapWord = 'Calm' | 'Busy' | 'Overlap'
export type ItemStatus = 'Studying' | 'Not started' | 'Date changed' | 'Done'

/** AI-written text. `text` is null when the model was unavailable or the number guard rejected it. */
export type AiText = { text: string | null; state: 'ai' | 'basic'; numbersChecked: boolean }

export type ApiError = { error: { code: string; message: string; requestId: string; fields?: string[] } }

// ---- Auth ----

export type SyncState = 'synced' | 'syncing' | 'canvas_session_expired' | 'extension_missing'

export type Me = {
  user: { id: string; name: string; initials: string; role: 'student' | 'supporter' | 'admin'; year?: string; major?: string; timezone: string }
  csrfToken: string
  sync: { state: SyncState; lastSyncAt: Iso | null }
  needsYouCount: number
}

// ---- Extension and first sync (contract 3.2, Connect screen) ----

/** POST /api/extension/pair-code: a one-time code ("ABCD-EFGH") the student types into the extension. */
export type PairCodeResponse = { code: string; expiresAt: Iso }
/** GET /api/extension/devices: paired devices that are not revoked. */
export type Device = { id: string; name: string; lastSeenAt: Iso | null }
export type DevicesResponse = { devices: Device[]; latestSyncId?: string | null }
/** One line of the first-sync log. `text` is plain text; " · " separates the label from its count. */
export type SyncLine = { text: string; done: boolean }
/** GET /api/sync/{syncId}. `done` is true once the sync finished or failed; `failed` says which. */
export type SyncProgress = { done: boolean; failed: boolean; progress: number; headline: string; lines: SyncLine[] }

// ---- Decision cards and notifications ----

export type CardKind = 'change' | 'question' | 'held' | 'update'
export type CardState = 'applied' | 'undone' | 'reverted' | 'open' | 'answered'
export type CardAction =
  | 'undo_plan' | 'redo_plan' | 'revert_date' | 'redo_all'
  | 'answer_yes' | 'answer_no' | 'change_answer'
  | 'see_source' | 'read_source'
  /** Navigation only: a link to the plan (an `update` card such as "Plan rebuilt for this week"). */
  | 'open_plan'

export type DecisionCard = {
  id: string
  kind: CardKind
  state: CardState
  classKey: ClassKey
  title: string
  createdAt: Iso
  explanation: AiText
  changed: string | null
  effects: string[]
  quote: { text: string; sourceId: string; sourceLabel: string } | null
  /** Runway's certainty for question cards, 0..1 */
  certainty: number | null
  answer?: 'yes' | 'no'
  /** The buttons the UI may show. Render from this, never from guesses. */
  actions: CardAction[]
  plan?: { from: string; to: string }
  date?: { item: string; from: Iso; to: Iso }
}

export type NotificationsResponse = {
  items: DecisionCard[]
  counts: { needsYou: number; updates: number }
}

export type DecisionActionResponse = { card: DecisionCard; planVersion: string }

// ---- Study Buddy corrections ----

/** A change the student can apply (POST /api/buddy/corrections). Nothing is written until Apply. */
export type BuddyProposal = {
  assessmentId: string
  classKey: ClassKey
  /** "MATH 340 Midterm 2" */
  item: string
  kind: 'cancellation' | 'date_change' | 'completion' | 'remove_blocks' | 'add_block'
  /** The student said it is only a placeholder (applied as a cancellation). */
  placeholder: boolean
  dueAt: Iso | null
  newDue: Iso | null
  /** remove_blocks: the study blocks to take out. Empty for the other kinds. */
  blocks: { id: string; start: Iso; end: Iso }[]
  /** add_block: the exact start the planner found, and the length in minutes. */
  start: Iso | null
  minutes: number | null
}

/** One request to POST /api/buddy/blocks/apply (also what Undo posts). */
export type BuddyBlockStep =
  | { kind: 'remove_blocks'; blockIds: string[] }
  | { kind: 'add_block'; assessmentId: string; start: Iso; minutes: number }

/** Answer of POST /api/buddy/blocks/apply: `undo` is the steps that put it back, in order. */
export type BuddyBlocksApplied = { note: string; planVersion: string; undo: BuddyBlockStep[] }

export type BuddyReply = { reply: string; proposals: BuddyProposal[] }

// ---- Home and classes ----

export type ClassSummary = {
  key: ClassKey
  code: string
  short: string
  /** design token name, e.g. "class-stat" (not a hex value) */
  color: string
  /** The grade, goal and confidence are null until Canvas reports a grade, the student sets a goal and Runway has a number. */
  letter: string | null
  grade: number | null
  goal: { letter: string; pct: number } | null
  confidence: number | null
  label: ClassLabel | null
  /** Null when no work is left ahead. */
  next: { item: string; dueAt: Iso } | null
  /**
   * This class's own letter boundaries, best letter first. `source` is "syllabus" when the syllabus
   * gave a consistent scale, "default" for the UW scale. Optional so the demo data need not carry it.
   */
  scale?: { source: 'syllabus' | 'default'; cutoffs: { letter: string; minPct: number }[] }
  /** Where `grade` sits on `scale`: null until Canvas reports a grade. */
  standing?: ClassStanding | null
}

/** "B, 3.1 points above the B cut-off, 1.9 to AB". Next fields are null at the top letter. */
export type ClassStanding = {
  letter: string
  floorPct: number
  pointsAboveFloor: number
  nextLetter: string | null
  nextAtPct: number | null
  pointsToNext: number | null
}

/**
 * What was read from one class's syllabus. `status`: none (nothing read yet), ok, held (the text
 * tried to instruct an assistant, nothing kept) or empty (read, nothing usable). Quotes are the
 * syllabus's own words.
 */
export type ClassSyllabus = {
  status: 'none' | 'ok' | 'held' | 'empty'
  scale: { source: 'syllabus' | 'default'; cutoffs: { letter: string; minPct: number }[] }
  standing: ClassStanding | null
  groups: { name: string | null; weightPct: number | null }[]
  assessments: { name: string | null; kind: string | null; date: string | null }[]
  policies: { topic: string | null; quote: string | null }[]
  conflicts: { name: string; syllabusDate: string; canvasDate: string; quote: string }[]
  sources: string[]
  readAt: string | null
  /** Files Runway downloaded for this class: `ok`, or why no text came out (`unsupported`, `blocked`, `error`). */
  files?: { name: string; status: string }[]
}

/** Response of GET /api/classes. */
export type ClassesResponse = { classes: ClassSummary[] }

export type ComingUpItem = {
  id: string
  classKey: ClassKey
  title: string
  dueAt: Iso
  status: ItemStatus | null
  movedFrom: Iso | null
}

export type Home = {
  today: string
  term: { week: number; weeks: number }
  greeting: { firstName: string; dueThisWeek: number; focusClassKey: ClassKey | null }
  nextBlock: { id: string; startsAt: Iso } | null
  needsYou: DecisionCard[]
  plannedThisWeek: { hours: number; classCount: number; onTimePct: number; avgDaysEarly: number }
  classes: ClassSummary[]
  comingUp: ComingUpItem[]
  hoursByDay: { date: string; hours: number; isToday: boolean }[]
  plannedAround: string[]
  comingWeeks: { weekStart: string; band: Band; summary: string }[]
  whatChanged: DecisionCard | null
  alsoToday: { kind: CardKind; title: string; body: string; href: string }[]
}

export type WhyRow = { dir: 'up' | 'down' | 'flat'; text: string; source: { id: string; label: string } }

/** A class's confidence as the class page and the goal route send it. */
export type ClassConfidence = { label: ClassLabel; value: number; previous: number | null; reason: string | null; student: number | null; blend: number }

export type ClassDetail = {
  class: { key: ClassKey; code: string; name: string; instructor: string }
  /** Each field is null while Canvas has no grade for the class yet (contract 3.3, "Nulls"). */
  grade: { canvas: number | null; forConfidence: number | null; letter: string | null }
  /** Null until the student sets a goal. */
  goal: { letter: string; pct: number } | null
  /** Null until Runway has a confidence number for the class (no graded work scored yet). */
  confidence: ClassConfidence | null
  /** Empty when the syllabus weights are not known; the hero then leaves the sentence out. */
  finalNeeded: Record<string, number>
  why: WhyRow[]
  /** The class-standing explanation under the Why rows (null: no note). */
  standingNote?: string | null
  /** What Runway read from this class's syllabus. Optional so the demo data need not carry it. */
  syllabus?: ClassSyllabus
  toStudy: {
    topic: string
    quote: string | null
    /** Who said the quote, e.g. "Prof. Lee · Quiz 3 feedback". */
    quoteSource?: string | null
    /** "Keep doing": a strength, no time planned for it. */
    keep?: boolean
    inPlan: { blockId: string; startsAt: Iso; hours: number } | null
  }[]
  comingUp: { title: string; dueAt: Iso; sourceNote: string; kind?: 'exam' | 'final' | 'assignment' }[]
}

/** GET /api/sources/{id}: the source behind a derived number, for the side drawer. */
export type SourceDoc = {
  id: string
  kind: 'announcement' | 'grade' | 'stats' | 'gradebook' | 'feedback' | 'history' | 'syllabus'
  title: string
  /** "Prof. Dana Lee · STAT 301 · Canvas announcement" */
  meta: string
  /** Plain text of the source. */
  text: string
  /** The part of `text` the derived line rests on; shown highlighted. */
  highlight: string | null
}

/** Response of PUT /api/classes/{key}/confidence. blend is the mean of the two values. */
export type ConfidenceResult = { student: number; runway: number; blend: number }

/** UW letters a student can aim for (PUT /api/classes/{key}/goal). The server derives the percent. */
export type GoalLetter = 'A' | 'AB' | 'B' | 'BC' | 'C'

/** Response of PUT /api/classes/{key}/goal: the stored goal and the class's confidence against it. */
export type GoalResult = { goal: { letter: string; pct: number }; confidence: ClassConfidence | null }

// ---- Plan ----

export type PlanBlock = {
  id: string
  classKey: ClassKey
  title: string
  startsAt: Iso
  endsAt: Iso
  done: boolean
  why: AiText
  /** What to study in this block ("Outline the counter-argument"); null when the planner gave none. */
  study?: string | null
  /** Course material linked to the block (syllabus page, slides). */
  material?: { id: string; label: string }[]
  /** The assessment this block prepares for. */
  forItem?: { title: string; dueAt: Iso } | null
}

export type PlanWeek = {
  version: string
  updatedAt: Iso
  weekStart: string
  totalHours: number
  bandWord: Band
  quietNote: string | null
  notEverythingFits: { cut: string; moved: string } | null
  blocks: PlanBlock[]
  events: { id: string; title: string; startsAt: Iso; endsAt: Iso }[]
  deadlines: { classKey: ClassKey; title: string; dueAt: Iso }[]
}

/** GET /api/plan/term: busyness for every week of the term (Week / Term toggle). */
export type TermWeek = {
  weekStart: string
  label: string
  score: number
  band: Band
  past: boolean
  /** One plain line, e.g. "2 exams + project". */
  summary: string | null
  items: { classKey: ClassKey; title: string; dueAt: Iso; kind: 'exam' | 'assignment' | 'event' }[]
}
export type PlanTerm = { weeks: TermWeek[]; currentWeekStart: string }

/** GET /api/plan/versions */
export type PlanVersion = { version: string; createdAt: Iso; reason: string; current: boolean }
export type PlanVersionsResponse = { versions: PlanVersion[] }

/** GET /api/plan/free-slots?week=… (read-only list for "Add time back"). */
export type FreeSlot = { startsAt: Iso; endsAt: Iso; hours: number }
export type FreeSlotsResponse = { weekStart: string; slots: FreeSlot[] }

/** POST /api/plan/versions/{v}/restore, /api/plan/blocks/{id}/done, /skip: the new current week. */
export type PlanWriteResponse = { plan: PlanWeek; planVersion: string }

/** One assessment whose prep window touches the week (GET /api/plan/glance). */
export type GlanceLane = {
  assessmentId: string
  classKey: ClassKey
  name: string
  /** Due-tile text, e.g. "P5 due", "STAT midterm". */
  short: string
  /** The confidence level the lead time came from (the preview's override when one is set). */
  label: ClassLabel
  /** Local date prep starts; the bar runs from here to the day before `dueAt`. */
  prepStartsOn: string
  dueAt: Iso
  startedBeforeWeek: boolean
  endsAfterWeek: boolean
  /** Lead time in days (confidence + assessment type). */
  startsAheadDays: number
}

export type Glance = {
  weekStart: string
  /** The weeks the picker offers, in order (this week and the upcoming ones). */
  weeks: { weekStart: string; label: string }[]
  headline: { band: Band; text: string }
  /** One plain sentence under the headline; null when there is nothing to say. */
  summary: string | null
  /** One chip per class: `name` is the course prefix ("COMP SCI"), `label` the level in use. */
  confidenceChips: { classKey: ClassKey; name: string; label: ClassLabel }[]
  /** Sorted by due date. */
  lanes: GlanceLane[]
  /** Seven days, Mon to Sun: lanes active that day (prep start through due day). */
  overlap: { date: string; count: number; word: OverlapWord }[]
  calendar: { title: string; startsAt: Iso; endsAt: Iso }[]
}

/** POST /api/plan/glance/preview body: a what-if. The response is a `Glance`; the real plan never changes. */
export type GlancePreviewRequest = { week: string; confidenceOverrides: Record<ClassKey, ClassLabel> }
// ---- Settings, privacy and sharing (contract 3.7) ----

export type Autonomy = 'ask_first' | 'do_and_tell'

/** One row of "What Runway stores" (SOURCE / STORED / NEVER). */
export type StoredRow = { source: string; stored: string; never: string }

/** GET /api/settings. Devices come from GET /api/extension/devices (contract 3.2). */
/** Which Canvas files the extension may download: only syllabus files, or the class's other files too. */
export type CanvasFiles = 'syllabus' | 'course_files'
/** The largest file the extension may download, in MB. */
export type MaxFileMb = 2 | 5 | 10

export type Settings = {
  autonomy: Autonomy
  plainBackdrop: boolean
  canvasFiles: CanvasFiles
  maxFileMb: MaxFileMb
  canvas: { host: string; lastSyncAt: Iso | null }
  stored: StoredRow[]
  /** "Gemini on Vertex AI"; `note` is an extra sentence only when the team has verified it. */
  provider: { name: string; note: string | null }
}

/** PATCH /api/settings body; returns the new `Settings`. */
export type SettingsPatch = Partial<Pick<Settings, 'autonomy' | 'plainBackdrop' | 'canvasFiles' | 'maxFileMb'>>

export type SharingScope = 'status' | 'schedule' | 'grades'
export type Relationship = 'Parent' | 'Advisor' | 'Tutor'

export type Supporter = {
  id: string
  /** The name the student knows them by ("Mom"). */
  name: string
  initials: string
  relationship: Relationship
  scopes: SharingScope[]
  lastViewedAt: Iso | null
}

/** An invite the person hasn't accepted yet (QA1 L4). `email` null = anyone with the code. Newest first. The code stops working at `expiresAt` (7 days). */
export type PendingInvite = { id: string; email: string | null; relationship: Relationship; scopes: SharingScope[]; sentAt: Iso; expiresAt: Iso }

/** GET /api/sharing. `viewLog` and `pendingInvites` are newest first. */
export type SharingResponse = {
  supporters: Supporter[]
  pendingInvites: PendingInvite[]
  viewLog: { at: Iso; text: string }[]
  neverShareable: string[]
}

/**
 * POST /api/sharing/invites ("Create code"). No email is sent. `email` null = anyone with the code;
 * an address = only that address can use it. `scopes` holds only what the student switched on; `grades`
 * is never sent unless chosen. 400 `validation_failed` with `fields: ["email"]` for a bad address.
 * The response carries the code ("K7QM4-XPA9R", shown once: only its hash is stored) and `link`,
 * `{origin}/join/{code}`. It works once, until `expiresAt` (7 days).
 */
export type InviteRequest = { email: string | null; relationship: Relationship; scopes: SharingScope[] }
export type InviteResponse = { invite: { id: string; email: string | null; relationship: Relationship; scopes: SharingScope[]; code: string; link: string; expiresAt: Iso } }

/**
 * POST /api/invites/{code}/accept (public: the code is the credential; case, spaces and the dash are
 * ignored). A signed-in supporter sends nothing and their account is linked. Anyone else sends the
 * account to create (`email` must match the invite when it was made for an address) and is signed in.
 * 404 for an unknown, used, expired or not-yours code, 403 `wrong_role` for a signed-in student or
 * admin, 409 `already_sharing` when this supporter already sees the student.
 */
export type AcceptInviteRequest = { email: string; password: string; name: string }
export type AcceptInviteResponse = { user: { id: string; name: string; initials: string; role: 'supporter' }; student: { name: string } }

/** POST /api/data/delete body. The server deletes everything and ends the session. */
export type DeleteRequest = { confirm: 'DELETE' }

// ---- Supporter (contract 3.8) ----

export type WeekLoad = 'Light' | 'Normal' | 'Heavy' | 'Crunch'
/** One week of the 3-week busy strip; `start` is the Monday. */
export type BusyWeek = { start: Iso; load: WeekLoad }

/** GET /api/supporter/students: one card per student who shares. Only shared fields exist. */
export type RosterStudent = {
  id: string
  name: string
  /** "Junior · Statistics" */
  meta: string
  shares: SharingScope[]
  labelCounts: Partial<Record<ClassLabel, number>>
  weeks: BusyWeek[]
  updatedAt: Iso
}
export type RosterResponse = { supporter: { name: string; initials: string; role: string }; students: RosterStudent[] }

/**
 * The AI brief, written only from what the student shares. `paragraph` holds `{0}`, `{1}`, … where
 * `dataChips[i]` sits inline. Every date and count in it passed the same `numbersChecked` check as other AI text.
 */
export type SupporterBrief = { headline: string; paragraph: string; dataChips: string[]; suggestions: string[]; footnote: string }

/** A class row. `grade` exists only when the student shares grades. */
export type SupporterClass = { key: ClassKey; code: string; label: ClassLabel; grade?: number }

/** GET /api/supporter/students/{id}/summary. The server logs the view for the student. */
export type SupporterSummary = {
  student: { id: string; name: string; firstName: string }
  shares: SharingScope[]
  updatedAt: Iso
  brief: SupporterBrief | null
  classes: SupporterClass[]
  weeks: BusyWeek[]
}

/** POST /api/supporter/students/{id}/notes. 400 `validation_failed` with `fields: ["text"]` when empty or over 500. */
export type NoteRequest = { text: string }

// ---- Admin (contract 3.9) ----

/** GET /api/admin/stats. `example: true` while the numbers are made up; the page then shows "Example numbers". */
export type AdminStats = {
  example: boolean
  runsToday: number
  finishedPct: number
  latencyP50s: number
  latencyP95s: number
  tokensToday: string
  costToday: number
  held: number
  heldNewSince: { count: number; at: Iso } | null
}

/** One row of GET /api/admin/runs. `student` is a hashed id, never a name. `held` = something in the run was held. */
export type AdminRun = { id: string; student: string; trigger: string; result: string; held: boolean; seconds: number; at: Iso }
export type AdminRunsResponse = { runs: AdminRun[]; nextCursor: string | null }

/** GET /api/admin/runs/{id}: numbered trace lines; a refused step starts with "REFUSED". */
export type AdminTrace = { id: string; steps: string[] }

/** GET /api/admin/held. `why` completes "Held because: …". */
export type HeldItem = { id: string; what: string; student: string; why: string; at: Iso }
export type HeldResponse = { items: HeldItem[] }

/** GET /api/admin/usage: model usage by day. */
export type UsageResponse = { example: boolean; days: { day: Iso; tokensM: number; cost: number }[] }

/** GET /api/admin/evals: the latest real run of eval/results.json, grouped by case tags. */
export type EvalsResponse = {
  model: string
  runAt: Iso
  total: number
  passed: number
  groups: { name: string; passed: number; n: number }[]
  failures: { id: string; note: string }[]
}

/** GET /api/admin/users: accounts by hashed id and role, newest first. Never a name or email. */
export type AdminUsersResponse = { users: { id: string; role: 'student' | 'supporter' | 'admin'; createdAt: Iso }[] }

// --- Revision sets (POST /api/classes/{key}/revision) --------------------------------------

/** One practice question. The answer and its excerpt come from one of the class's own files. */
export type RevisionQuestion = {
  question: string
  choices: string[]
  correctIndex: number
  answer: string
  topic: string
  source: { name: string; excerpt: string }
}

/** A revision set for the class's next exam or quiz. Made on request; nothing is stored. */
export type RevisionSet = {
  classKey: string
  exam: { name: string; date: string; type: 'exam' | 'final' | 'quiz' }
  questions: RevisionQuestion[]
  requested: number
  verified: number
  materialsUsed: number
  materialsHeld: number
}
