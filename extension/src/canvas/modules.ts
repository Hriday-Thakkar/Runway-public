// Walking a course's modules to find the syllabus and the course documents
// (docs/canvas-ingest-spec.md section 3.3). Pure functions; the crawler does the reads.

import { id, list, obj, str, text, type Raw } from './parse.ts'

// Keyword lists matched as plain substrings of the lower-cased title (no regular expressions on
// Canvas text, so no pattern can be made slow by a crafted title).
export const SYLLABUS_WORDS = ['syllabus', 'course info', 'course outline', 'schedule', 'calendar', 'grading', 'policies']
const SYLLABUS_MODULE_WORDS = ['syllabus', 'course info']
const PRIORITY_WORDS = ['exam', 'midterm', 'quiz', 'schedule', 'due', 'syllabus', 'project', 'homework']

/** True when the text contains any of the words, ignoring case. */
export function hasAny(text: string, words: readonly string[]): boolean {
  const lower = text.toLowerCase()
  return words.some((word) => lower.includes(word))
}

export type ItemType = 'Page' | 'File' | 'ExternalUrl' | 'ExternalTool' | 'SubHeader' | 'Assignment' | 'Quiz' | 'Discussion' | string

export interface ModuleItem {
  itemId: number
  moduleIndex: number // 0 = first module
  position: number
  title: string
  type: ItemType
  indent: number
  pageUrl: string | null // for Page items
  contentId: number | null // for File items
  externalUrl: string | null
  syllabusCandidate: boolean
}

/** Flatten modules (with their items) in course order, marking syllabus candidates. */
export function moduleItems(modules: unknown[]): ModuleItem[] {
  const out: ModuleItem[] = []
  modules.map(obj).forEach((module, moduleIndex) => {
    // A module named for the syllabus ("Syllabus", "Course info") makes all its items candidates.
    const syllabusModule = hasAny(str(module.name) ?? '', SYLLABUS_MODULE_WORDS)
    const items = list(module.items).map(obj)
    // A SubHeader whose title matches makes the items indented under it candidates, until the
    // next SubHeader of equal or lower indent.
    let headerIndent: number | null = null
    items.forEach((item, position) => {
      const itemId = id(item.id)
      const title = str(item.title) ?? ''
      const type = str(item.type) ?? ''
      const indent = typeof item.indent === 'number' ? item.indent : 0
      if (type === 'SubHeader') {
        headerIndent = hasAny(title, SYLLABUS_WORDS) ? indent : null
      } else if (headerIndent !== null && indent <= headerIndent) {
        // An item back at the header's indent (or lower) is no longer under it.
        headerIndent = null
      }
      if (itemId === null) return
      const underHeader = headerIndent !== null && type !== 'SubHeader'
      out.push({
        itemId,
        moduleIndex,
        position,
        title,
        type,
        indent,
        pageUrl: text(item.page_url),
        contentId: id(item.content_id),
        externalUrl: text(item.external_url),
        syllabusCandidate:
          type !== 'SubHeader' && (hasAny(title, SYLLABUS_WORDS) || underHeader || syllabusModule),
      })
    })
  })
  return out
}

/** A document's purpose from its title only (a keyword rule; no model in the extension). */
export function purposeOf(title: string): 'syllabus' | 'schedule' | 'exam_info' | 'lecture' | 'other' {
  if (/syllabus|course info|course outline|policies/i.test(title)) return 'syllabus'
  if (/schedule|calendar|due dates/i.test(title)) return 'schedule'
  if (/exam|midterm|final|quiz/i.test(title)) return 'exam_info'
  if (/lecture|notes|slides|week \d+|class \d+/i.test(title)) return 'lecture'
  return 'other'
}

/**
 * The order to read documents in: syllabus candidates first (in course order), then the rest,
 * newest module first, titles with priority words ahead of the others.
 */
export function readingOrder(items: ModuleItem[]): ModuleItem[] {
  const readable = items.filter((i) => i.type === 'Page' || i.type === 'File')
  const candidates = readable.filter((i) => i.syllabusCandidate)
  const rest = readable
    .filter((i) => !i.syllabusCandidate)
    .sort((a, b) => {
      const pa = hasAny(a.title, PRIORITY_WORDS) ? 0 : 1
      const pb = hasAny(b.title, PRIORITY_WORDS) ? 0 : 1
      if (pa !== pb) return pa - pb
      if (a.moduleIndex !== b.moduleIndex) return b.moduleIndex - a.moduleIndex
      return a.position - b.position
    })
  return [...candidates, ...rest]
}

export function itemsCountShort(module: Raw): boolean {
  const count = typeof module.items_count === 'number' ? module.items_count : 0
  return count > list(module.items).length && text(module.items_url) !== null
}
