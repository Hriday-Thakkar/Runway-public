import { describe, expect, it } from 'vitest'
import { moduleItems, purposeOf, readingOrder } from '../src/canvas/modules.ts'

const item = (id: number, title: string, type: string, indent = 0, extra: Record<string, unknown> = {}) => ({ id, title, type, indent, ...extra })

describe('module walker (spec 3.3)', () => {
  it('finds a syllabus item indented under a matching SubHeader', () => {
    const items = moduleItems([
      {
        name: 'Week 1',
        items: [
          item(1, 'Course info', 'SubHeader', 0),
          item(2, 'Read me first', 'Page', 1, { page_url: 'read-me' }),
          item(3, 'Office hours', 'Page', 1, { page_url: 'oh' }),
          item(4, 'Lecture 1 slides', 'Page', 0, { page_url: 'l1' }),
          item(5, 'Lecture notes', 'SubHeader', 0),
          item(6, 'Notes 1', 'Page', 1, { page_url: 'n1' }),
        ],
      },
    ])
    expect(items.filter((i) => i.syllabusCandidate).map((i) => i.itemId)).toEqual([2, 3])
  })

  it('a title alone makes a candidate; so does a module named for the syllabus', () => {
    const items = moduleItems([
      { name: 'Module 1', items: [item(1, 'syllabus', 'Page', 0, { page_url: 'syllabus' })] },
      { name: 'Syllabus', items: [item(2, 'Read this', 'Page', 0, { page_url: 'r' })] },
      { name: 'Week 2', items: [item(3, 'Notes 2', 'Page', 0, { page_url: 'n2' })] },
    ])
    expect(items.map((i) => [i.itemId, i.syllabusCandidate])).toEqual([[1, true], [2, true], [3, false]])
  })

  it('reads syllabus candidates first, then priority titles, newest module first', () => {
    const items = moduleItems([
      { name: 'Week 1', items: [item(1, 'Notes 1', 'Page', 0, { page_url: 'n1' }), item(2, 'Schedule', 'Page', 0, { page_url: 's' })] },
      { name: 'Week 2', items: [item(3, 'Notes 2', 'Page', 0, { page_url: 'n2' }), item(4, 'Midterm review', 'File', 0, { content_id: 9 })] },
      { name: 'Links', items: [item(5, 'Course site', 'ExternalUrl', 0, { external_url: 'https://x.example.org' })] },
    ])
    expect(readingOrder(items).map((i) => i.itemId)).toEqual([2, 4, 3, 1])
  })

  it('labels documents by title only', () => {
    expect(purposeOf('Syllabus Fall 2026')).toBe('syllabus')
    expect(purposeOf('Course schedule')).toBe('schedule')
    expect(purposeOf('Midterm 2 info')).toBe('exam_info')
    expect(purposeOf('Lecture 14 slides')).toBe('lecture')
    expect(purposeOf('Welcome')).toBe('other')
  })
})
