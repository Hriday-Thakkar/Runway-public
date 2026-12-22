import { describe, expect, it } from 'vitest'
import { crawl, syllabusFileRank, type PendingFile } from '../src/canvas/crawl.ts'
import { createCanvasClient } from '../src/canvas/http.ts'
import { bytesMatchName, uploadSyllabusFiles } from '../src/sync.ts'
import { CANVAS_HOST, RUNWAY_BASE, fakeFetch, type Route } from './fakeCanvas.ts'
import { ENGL, canvasRoutes } from './fixtures/canvas.ts'

const NOW = new Date('2026-12-05T18:00:00Z')
const H = `https://${CANVAS_HOST}`
const TOKEN = 'rwd_test_device_token'
const PDF = new Uint8Array([0x25, 0x50, 0x44, 0x46, 0x2d, ...new TextEncoder().encode('1.4 syllabus text '.repeat(80))])
const DOCX = new Uint8Array([0x50, 0x4b, 0x03, 0x04, ...new Uint8Array(1500)])

const meta = (id: number, name: string, type: string, extra: Record<string, unknown> = {}) => ({
  id, display_name: name, 'content-type': type, size: 20_000, updated_at: '2026-12-01T00:00:00Z',
  url: `${H}/files/${id}/download?download_frd=1&verifier=SECRET${id}`, locked_for_user: false, ...extra,
})
const search = (files: unknown[]): Route => (url) => ({ body: url.searchParams.get('search_term') === 'syllabus' ? files : [] })

async function crawlWith(over: Record<string, Route>) {
  const fake = fakeFetch({ ...canvasRoutes(), ...over })
  const result = await crawl(createCanvasClient(CANVAS_HOST, fake.fetch), { now: NOW })
  return { ...result, requests: fake.requests }
}

describe('which files are syllabus files', () => {
  it('takes a file named for the syllabus that a Files search finds, and keeps its download link out of the payload', async () => {
    const { syllabusFiles, payload } = await crawlWith({
      [`/api/v1/courses/${ENGL}/files`]: search([meta(9100, 'ENGL 201 Syllabus.pdf', 'application/pdf')]),
      '/api/v1/files/9100': { body: meta(9100, 'ENGL 201 Syllabus.pdf', 'application/pdf') },
    })
    expect(syllabusFiles.map((f) => [f.courseId, f.fileId, f.displayName])).toEqual([[ENGL, 9100, 'ENGL 201 Syllabus.pdf']])
    expect(syllabusFiles[0].downloadUrl).toContain('/files/9100/download')
    expect(JSON.stringify(payload)).not.toContain('verifier')
  })

  it('ignores a formula sheet, a rubric and a make-up form even when they sit beside the syllabus', async () => {
    const files = [
      meta(9101, 'Formula sheet.pdf', 'application/pdf'),
      meta(9102, 'Syllabus rubric.pdf', 'application/pdf'),
      meta(9103, 'Make-up exam form (syllabus).pdf', 'application/pdf'),
      meta(9104, 'ENGL 201 Syllabus.pdf', 'application/pdf'),
    ]
    const routes: Record<string, Route> = { [`/api/v1/courses/${ENGL}/files`]: search(files) }
    for (const f of files) routes[`/api/v1/files/${f.id}`] = { body: f }
    const { syllabusFiles } = await crawlWith(routes)
    expect(syllabusFiles.map((f) => f.fileId)).toEqual([9104])
  })

  it('prefers a PDF to a Word file and sends at most two per class', async () => {
    const files = [
      meta(9201, 'Syllabus.docx', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'),
      meta(9202, 'Syllabus.txt', 'text/plain'),
      meta(9203, 'Syllabus.pdf', 'application/pdf'),
    ]
    const routes: Record<string, Route> = { [`/api/v1/courses/${ENGL}/files`]: search(files) }
    for (const f of files) routes[`/api/v1/files/${f.id}`] = { body: f }
    const { syllabusFiles } = await crawlWith(routes)
    expect(syllabusFiles.map((f) => f.fileId)).toEqual([9203, 9201])
  })

  it('takes the one file the Syllabus tab links to whatever it is called, but not one of two', async () => {
    const tab = (links: string) => ({ ...canvasRoutes()[`/api/v1/courses/${ENGL}`], body: { ...(canvasRoutes()[`/api/v1/courses/${ENGL}`] as { body: object }).body, syllabus_body: links } })
    const one = await crawlWith({
      [`/api/v1/courses/${ENGL}`]: tab(`<p><a href="${H}/courses/${ENGL}/files/9301" data-api-endpoint="${H}/api/v1/courses/${ENGL}/files/9301">Course policies</a></p>`),
      '/api/v1/files/9301': { body: meta(9301, 'Course policies.pdf', 'application/pdf') },
    })
    expect(one.syllabusFiles.map((f) => f.fileId)).toEqual([9301])
    const two = await crawlWith({
      [`/api/v1/courses/${ENGL}`]: tab(`<a href="${H}/courses/${ENGL}/files/9301">Course policies</a> <a href="${H}/courses/${ENGL}/files/9302">Reading list</a>`),
      '/api/v1/files/9301': { body: meta(9301, 'Course policies.pdf', 'application/pdf') },
      '/api/v1/files/9302': { body: meta(9302, 'Reading list.pdf', 'application/pdf') },
    })
    expect(two.syllabusFiles).toEqual([])
  })

  it('skips a locked file, an oversize file and a type it does not read', async () => {
    const files = [
      meta(9401, 'A Syllabus.pdf', 'application/pdf', { locked_for_user: true }),
      meta(9402, 'B Syllabus.pdf', 'application/pdf', { size: 11 * 1024 * 1024 }),
      meta(9403, 'C Syllabus.xlsx', 'application/vnd.ms-excel'),
    ]
    const routes: Record<string, Route> = { [`/api/v1/courses/${ENGL}/files`]: search(files) }
    for (const f of files) routes[`/api/v1/files/${f.id}`] = { body: f }
    expect((await crawlWith(routes)).syllabusFiles).toEqual([])
  })

  it('ranks the kinds it reads', () => {
    expect(syllabusFileRank('a.PDF', null)).toBe(0)
    expect(syllabusFileRank('a.docx', null)).toBe(1)
    expect(syllabusFileRank('a', 'text/plain')).toBe(2)
    expect(syllabusFileRank('a.pptx', null)).toBeNull()
  })
})

describe('sending the files', () => {
  const pending = (id: number, name: string, size = 20_000): PendingFile => ({
    courseId: ENGL, fileId: id, displayName: name, contentType: null, size, updatedAt: '2026-12-01T00:00:00Z',
    downloadUrl: `${H}/files/${id}/download?download_frd=1&verifier=SECRET${id}`,
  })
  const setup = (canvas: Record<string, Route>, runway: Record<string, Route> = {}) => {
    const fake = fakeFetch(canvas, { '/api/ingest/files': { status: 202, body: { status: 'queued', fileStatus: 'ok' } }, ...runway })
    return { fake, client: createCanvasClient(CANVAS_HOST, fake.fetch) }
  }

  it('downloads with a GET from Canvas and posts the bytes to Runway with only the token, never the download link', async () => {
    const { fake, client } = setup({ '/files/9100/download': { bytes: PDF } })
    const record = await uploadSyllabusFiles(client, fake.fetch, RUNWAY_BASE, TOKEN, [pending(9100, 'ENGL 201 Syllabus.pdf')], {})
    const canvasCall = fake.requests.find((r) => r.url.startsWith(H))!
    expect(canvasCall.method).toBe('GET')
    expect(canvasCall.credentials).toBe('include')
    const post = fake.requests.find((r) => r.url.startsWith(RUNWAY_BASE))!
    expect(post.method).toBe('POST')
    expect(post.credentials).toBe('omit')
    expect(post.headers.Authorization).toBe(`Bearer ${TOKEN}`)
    const url = new URL(post.url)
    expect(url.pathname).toBe('/api/ingest/files')
    expect(Object.fromEntries(url.searchParams)).toEqual({ courseId: String(ENGL), fileId: '9100', name: 'ENGL 201 Syllabus.pdf' })
    expect(post.url).not.toContain('verifier')
    expect(Array.from(post.bodyBytes ?? [])).toEqual(Array.from(PDF))
    expect(record).toEqual({ [`${ENGL}:9100`]: '20000:2026-12-01T00:00:00Z' })
  })

  it('does not send a file again until its size or date changes', async () => {
    const { fake, client } = setup({ '/files/9100/download': { bytes: PDF } })
    const sent = { [`${ENGL}:9100`]: '20000:2026-12-01T00:00:00Z' }
    await uploadSyllabusFiles(client, fake.fetch, RUNWAY_BASE, TOKEN, [pending(9100, 'Syllabus.pdf')], sent)
    expect(fake.requests).toHaveLength(0)
    await uploadSyllabusFiles(client, fake.fetch, RUNWAY_BASE, TOKEN, [pending(9100, 'Syllabus.pdf', 21_000)], sent)
    expect(fake.requests.filter((r) => r.url.startsWith(RUNWAY_BASE))).toHaveLength(1)
  })

  it('does not send a login page that arrived instead of a PDF, and does not remember it', async () => {
    const page = new TextEncoder().encode('<html><body>Log in to Canvas '.repeat(40))
    const { fake, client } = setup({ '/files/9100/download': { bytes: page } })
    const record = await uploadSyllabusFiles(client, fake.fetch, RUNWAY_BASE, TOKEN, [pending(9100, 'Syllabus.pdf')], {})
    expect(fake.requests.filter((r) => r.url.startsWith(RUNWAY_BASE))).toHaveLength(0)
    expect(record).toEqual({})
  })

  it('a locked file does not stop the next one, and Runway refusing a file leaves it for the next sync', async () => {
    const { fake, client } = setup(
      { '/files/9100/download': { status: 403, raw: '' }, '/files/9101/download': { bytes: DOCX }, '/files/9102/download': { bytes: PDF } },
      { '/api/ingest/files': (url) => (url.searchParams.get('fileId') === '9102' ? { status: 409, body: { error: { code: 'too_many_files' } } } : { status: 202, body: { status: 'queued', fileStatus: 'ok' } }) },
    )
    const files = [pending(9100, 'A Syllabus.pdf'), pending(9101, 'B Syllabus.docx'), pending(9102, 'C Syllabus.pdf')]
    const record = await uploadSyllabusFiles(client, fake.fetch, RUNWAY_BASE, TOKEN, files, {})
    expect(Object.keys(record)).toEqual([`${ENGL}:9101`])
  })

  it('stops when Runway says the device is gone', async () => {
    const { fake, client } = setup(
      { '/files/9100/download': { bytes: PDF }, '/files/9101/download': { bytes: PDF } },
      { '/api/ingest/files': { status: 401, body: { error: { code: 'not_signed_in' } } } },
    )
    await uploadSyllabusFiles(client, fake.fetch, RUNWAY_BASE, TOKEN, [pending(9100, 'A Syllabus.pdf'), pending(9101, 'B Syllabus.pdf')], {})
    expect(fake.requests.filter((r) => r.url.startsWith(H))).toHaveLength(1)
  })

  it('only downloads from the Canvas host and only over https', async () => {
    const { fake, client } = setup({})
    const off = { ...pending(9100, 'Syllabus.pdf'), downloadUrl: 'https://elsewhere.example.com/files/1' }
    const record = await uploadSyllabusFiles(client, fake.fetch, RUNWAY_BASE, TOKEN, [off], {})
    expect(fake.requests).toHaveLength(0)
    expect(record).toEqual({})
  })

  it('knows a PDF and a Word file by their first bytes', () => {
    expect(bytesMatchName('a.pdf', PDF)).toBe(true)
    expect(bytesMatchName('a.pdf', DOCX)).toBe(false)
    expect(bytesMatchName('a.docx', DOCX)).toBe(true)
    expect(bytesMatchName('a.txt', new TextEncoder().encode('plain text of a syllabus here'))).toBe(true)
    expect(bytesMatchName('a.txt', new Uint8Array(3))).toBe(false)
  })
})
