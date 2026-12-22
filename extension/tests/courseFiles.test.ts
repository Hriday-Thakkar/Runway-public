import { describe, expect, it } from 'vitest'
import { crawl, type PendingFile } from '../src/canvas/crawl.ts'
import { createCanvasClient } from '../src/canvas/http.ts'
import { MAX_COURSE_UPLOADS_PER_SYNC, takeTurns, uploadCourseFiles } from '../src/sync.ts'
import { CANVAS_HOST, RUNWAY_BASE, fakeFetch, type Route } from './fakeCanvas.ts'
import { ENGL, canvasRoutes } from './fixtures/canvas.ts'

// Course files (not the syllabus) are downloaded only when the student allowed them in Runway's
// settings, and only within the size limit they picked.

const NOW = new Date('2026-12-05T18:00:00Z')
const H = `https://${CANVAS_HOST}`
const TOKEN = 'rwd_test_device_token'
const PDF = new Uint8Array([0x25, 0x50, 0x44, 0x46, 0x2d, ...new TextEncoder().encode('1.4 lecture notes '.repeat(80))])
const MB = 1024 * 1024

const meta = (id: number, name: string, extra: Record<string, unknown> = {}) => ({
  id, display_name: name, 'content-type': 'application/pdf', size: 20_000, updated_at: '2026-12-01T00:00:00Z',
  url: `${H}/files/${id}/download?download_frd=1&verifier=SECRET${id}`, locked_for_user: false, ...extra,
})
const pending = (id: number, name: string, size = 20_000): PendingFile => ({
  courseId: ENGL, fileId: id, displayName: name, contentType: 'application/pdf', size, updatedAt: '2026-12-01T00:00:00Z',
  downloadUrl: `${H}/files/${id}/download?download_frd=1&verifier=SECRET${id}`,
})
const settings = (canvasFiles: string, maxFileBytes = 10 * MB): Route => ({ body: { canvasFiles, maxFileBytes } })

function setup(runway: Record<string, Route>, canvas: Record<string, Route> = {}) {
  const fake = fakeFetch(canvas, { '/api/ingest/files': { status: 202, body: { status: 'saved', fileStatus: 'ok' } }, ...runway })
  return { fake, client: createCanvasClient(CANVAS_HOST, fake.fetch) }
}

describe('which files are course files', () => {
  it('keeps a readable file that is not the syllabus apart, and its link out of the payload', async () => {
    const files = [meta(9501, 'Week 12 notes.pdf'), meta(9502, 'ENGL 201 Syllabus.pdf')]
    const routes: Record<string, Route> = {
      ...canvasRoutes(),
      [`/api/v1/courses/${ENGL}/files`]: { body: files },
    }
    for (const f of files) routes[`/api/v1/files/${f.id}`] = { body: f }
    const fake = fakeFetch(routes)
    const result = await crawl(createCanvasClient(CANVAS_HOST, fake.fetch), { now: NOW })
    expect(result.syllabusFiles.map((f) => f.fileId)).toEqual([9502])
    expect(result.courseFiles.map((f) => f.fileId)).toContain(9501)
    expect(result.courseFiles.map((f) => f.fileId)).not.toContain(9502)
    expect(JSON.stringify(result.payload)).not.toContain('verifier')
  })
})

describe('sending course files', () => {
  it('downloads nothing while the student keeps syllabus only', async () => {
    const { fake, client } = setup({ '/api/ingest/file-settings': settings('syllabus') }, { '/files/9501/download': { bytes: PDF } })
    const record = await uploadCourseFiles(client, fake.fetch, RUNWAY_BASE, TOKEN, [pending(9501, 'Week 12 notes.pdf')], {})
    expect(record).toEqual({})
    expect(fake.requests.filter((r) => r.url.startsWith(H))).toHaveLength(0)
    expect(fake.requests.map((r) => new URL(r.url).pathname)).toEqual(['/api/ingest/file-settings'])
  })

  it('downloads nothing when the settings cannot be read', async () => {
    const { fake, client } = setup({ '/api/ingest/file-settings': { status: 500, body: {} } }, { '/files/9501/download': { bytes: PDF } })
    expect(await uploadCourseFiles(client, fake.fetch, RUNWAY_BASE, TOKEN, [pending(9501, 'Week 12 notes.pdf')], {})).toEqual({})
    expect(fake.requests.filter((r) => r.url.startsWith(H))).toHaveLength(0)
  })

  it('when allowed, sends each file once as a course file, with the token and never the link', async () => {
    const { fake, client } = setup({ '/api/ingest/file-settings': settings('course_files') }, { '/files/9501/download': { bytes: PDF } })
    const record = await uploadCourseFiles(client, fake.fetch, RUNWAY_BASE, TOKEN, [pending(9501, 'Week 12 notes.pdf')], {})
    const post = fake.requests.find((r) => r.method === 'POST')!
    const url = new URL(post.url)
    expect(url.pathname).toBe('/api/ingest/files')
    expect(url.searchParams.get('purpose')).toBe('course')
    expect(post.headers.Authorization).toBe(`Bearer ${TOKEN}`)
    expect(post.url).not.toContain('verifier')
    expect(record).toEqual({ [`course:${ENGL}:9501`]: '20000:2026-12-01T00:00:00Z' })

    const again = setup({ '/api/ingest/file-settings': settings('course_files') }, { '/files/9501/download': { bytes: PDF } })
    await uploadCourseFiles(again.client, again.fake.fetch, RUNWAY_BASE, TOKEN, [pending(9501, 'Week 12 notes.pdf')], record)
    expect(again.fake.requests.filter((r) => r.method === 'POST')).toHaveLength(0)
  })

  it('skips a file over the size the student picked, and sends a few per sync', async () => {
    const canvas: Record<string, Route> = {}
    const files = [pending(9600, 'Big slides.pdf', 3 * MB)]
    for (let i = 1; i <= MAX_COURSE_UPLOADS_PER_SYNC + 2; i++) {
      files.push(pending(9600 + i, `Lecture ${i}.pdf`))
      canvas[`/files/${9600 + i}/download`] = { bytes: PDF }
    }
    const { fake, client } = setup({ '/api/ingest/file-settings': settings('course_files', 2 * MB) }, canvas)
    const record = await uploadCourseFiles(client, fake.fetch, RUNWAY_BASE, TOKEN, files, {})
    expect(Object.keys(record)).not.toContain(`course:${ENGL}:9600`)
    expect(Object.keys(record)).toHaveLength(MAX_COURSE_UPLOADS_PER_SYNC)
    expect(fake.requests.some((r) => r.url.includes('/files/9600/'))).toBe(false)
  })
})

describe('taking turns between classes', () => {
  const of = (courseId: number, fileId: number): PendingFile => ({ ...pending(fileId, `f${fileId}.pdf`), courseId })

  it('orders one file from each class in turn', () => {
    const files = [of(1, 11), of(1, 12), of(1, 13), of(2, 21), of(3, 31), of(3, 32)]
    expect(takeTurns(files).map((f) => f.fileId)).toEqual([11, 21, 31, 12, 32, 13])
  })

  it('a first sync reaches every class, and the next one moves on to new files', async () => {
    const files: PendingFile[] = []
    const canvas: Record<string, Route> = {}
    for (const c of [1, 2, 3]) for (let i = 0; i < 6; i++) {
      const id = c * 100 + i
      files.push(of(c, id))
      canvas[`/files/${id}/download`] = { bytes: PDF }
    }
    const first = setup({ '/api/ingest/file-settings': settings('course_files') }, canvas)
    const record = await uploadCourseFiles(first.client, first.fake.fetch, RUNWAY_BASE, TOKEN, files, {})
    const classes = (r: Record<string, string>) => new Set(Object.keys(r).map((k) => k.split(':')[1]))
    expect(classes(record)).toEqual(new Set(['1', '2', '3']))
    expect(Object.keys(record)).toHaveLength(MAX_COURSE_UPLOADS_PER_SYNC)

    const second = setup({ '/api/ingest/file-settings': settings('course_files') }, canvas)
    const after = await uploadCourseFiles(second.client, second.fake.fetch, RUNWAY_BASE, TOKEN, files, record)
    expect(Object.keys(after)).toHaveLength(18)
  })
})
