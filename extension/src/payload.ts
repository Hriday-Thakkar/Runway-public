// The body of `POST /api/ingest/sync`: contract 3.2 plus payload v2 (docs/canvas-ingest-spec.md
// section 4). Field for field the same as `backend/app/ingest/schemas.py`, which rejects unknown
// fields, so a name added here must be added there first. `tests/payload.test.ts` checks the
// limits below against that file.

// ----- limits (schemas.py) -------------------------------------------------------------------
export const MAX_COURSES = 50
export const MAX_SMALL_LIST = 200 // tabs, staff, links, documents, attachments, comments, dates
export const MAX_NAME = 500
export const MAX_URL = 2_048
export const MAX_BODY = 200_000
export const MAX_DOCUMENT_TEXT = 1_000_000

export type DocumentStatus = 'ok' | 'empty' | 'too_large' | 'unsupported' | 'blocked' | 'error'
export type PostedAtSource = 'posted_at' | 'delayed_post_at' | 'created_at'

export interface VisibleTab {
  label: string
  external: boolean
}

export interface StaffMember {
  id: string
  name: string | null
  role: 'teacher' | 'ta'
  roleLabel: string | null
}

export interface ExternalLink {
  title: string | null
  url: string
  kind: string | null
}

export interface CourseDocument {
  id: string
  purpose: string | null
  title: string | null
  source: string | null
  text?: string
  status: DocumentStatus
}

export interface Course {
  id: number
  name: string
  code: string | null
  term: string | null
  timeZone: string | null
  termStart: string | null // YYYY-MM-DD
  termEnd: string | null
  termSource: string | null
  applyAssignmentGroupWeights: boolean | null
  canvasCurrentScore: number | null
  canvasCurrentGrade: string | null
  syllabusBody: string | null
  instructorName: string | null
  visibleTabs: VisibleTab[]
  staff: StaffMember[]
  externalLinks: ExternalLink[]
  documents: CourseDocument[]
}

export interface GroupRules {
  dropLowest: number | null
  dropHighest: number | null
  neverDrop: number[]
}

export interface AssignmentGroup {
  courseId: number
  id: number
  name: string
  weight: number
  rules: GroupRules | null
}

export interface OtherDate {
  title: string | null
  dueAt: string | null
  unlockAt: string | null
  lockAt: string | null
}

export interface Assignment {
  courseId: number
  id: number
  name: string
  dueAt: string | null
  pointsPossible: number | null
  groupId: number | null
  unlockAt: string | null
  lockAt: string | null
  otherDates: OtherDate[]
  omitFromFinalGrade: boolean
  submissionTypes: string[]
  isQuiz: boolean
  htmlUrl: string | null
}

export interface Comment {
  author: string | null
  text: string
}

export interface Submission {
  assignmentId: number
  score: number | null
  submittedAt: string | null
  gradedAt: string | null
  classMean: number | null
  comments: Comment[]
}

export interface Attachment {
  id: string
  displayName: string
  contentType: string | null
}

export interface AnnouncementLink {
  url: string
  kind: string | null
}

export interface Announcement {
  courseId: number
  id: number
  title: string
  postedAt: string
  postedAtSource: PostedAtSource
  createdAt: string | null
  delayedPostAt: string | null
  authorId: string | null
  authorName: string | null
  isSectionSpecific: boolean
  attachments: Attachment[]
  hasImages: boolean
  links: AnnouncementLink[]
  body: string
}

export interface CourseFile {
  courseId: number
  id: number
  displayName: string
  url: string | null
  contentType: string | null
  size: number | null
  status: DocumentStatus | null
}

export interface CalendarEvent {
  courseId: number
  id: number
  title: string
  startAt: string | null
  endAt: string | null
  allDay: boolean
  locationName: string | null
}

/** A failed or skipped read. Never Canvas text: ids, a source name, a status and a reason. */
export interface SourceError {
  courseId: number | null
  source: string
  status: number | null
  reason: string | null
}

export interface SyncPayload {
  canvasHost: string
  capturedAt: string
  courses: Course[]
  assignmentGroups: AssignmentGroup[]
  assignments: Assignment[]
  submissions: Submission[]
  announcements: Announcement[]
  files: CourseFile[]
  calendarEvents: CalendarEvent[]
  sourceErrors: SourceError[]
}
