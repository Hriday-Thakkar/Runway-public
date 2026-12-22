// Guards on the parts a reviewer cannot see in a diff of src/: the manifest's permissions and the
// payload limits shared with the backend schema.
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import * as limits from '../src/payload.ts'

const read = (path: string) => readFileSync(fileURLToPath(new URL(path, import.meta.url)), 'utf8')

describe('manifest', () => {
  const manifest = JSON.parse(read('../static/manifest.json'))
  it('asks for no more than it needs', () => {
    expect(manifest.manifest_version).toBe(3)
    expect(manifest.permissions.sort()).toEqual(['alarms', 'storage'])
    for (const banned of ['cookies', 'tabs', 'webRequest', 'scripting', 'history', 'identity', '<all_urls>']) {
      expect(JSON.stringify(manifest)).not.toContain(`"${banned}"`)
    }
    // Only this computer up front; the Canvas and Runway sites are asked for at pairing.
    expect(manifest.host_permissions).toEqual(['http://localhost/*', 'http://127.0.0.1/*'])
    expect(manifest.optional_host_permissions).toEqual(['https://*/*'])
    expect(manifest.content_scripts).toBeUndefined()
  })
  it('allows no remote or inline script', () => {
    expect(manifest.content_security_policy.extension_pages).toBe("script-src 'self'; object-src 'none'; base-uri 'none'")
  })
})

describe('payload limits match backend/app/ingest/schemas.py', () => {
  const schema = read('../../backend/app/ingest/schemas.py')
  const value = (name: string) => {
    const match = schema.match(new RegExp(`^${name} = ([\\d_]+)`, 'm'))
    if (!match) throw new Error(`${name} not found in schemas.py`)
    return Number(match[1].replace(/_/g, ''))
  }
  it.each(['MAX_COURSES', 'MAX_SMALL_LIST', 'MAX_NAME', 'MAX_URL', 'MAX_BODY', 'MAX_DOCUMENT_TEXT'])('%s', (name) => {
    expect(limits[name as keyof typeof limits]).toBe(value(name))
  })
})

describe('the popup', () => {
  const html = read('../static/popup.html')
  it('has exactly one primary (ink) button per card', () => {
    for (const card of html.split('<section').slice(1)) {
      expect(card.match(/p-ink/g)?.length ?? 0).toBe(1)
    }
  })
  it('labels every input', () => {
    for (const [, inputId] of html.matchAll(/<input[^>]*\bid="([^"]+)"/g)) {
      expect(html).toContain(`for="${inputId}"`)
    }
  })
  it('uses no inline script', () => {
    expect(html).not.toMatch(/<script(?![^>]*\bsrc=)/)
  })
})
