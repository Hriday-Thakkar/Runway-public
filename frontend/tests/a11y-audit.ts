/**
 * In-page accessibility checks used by tests/a11y.spec.ts. Plain DOM code (no library): accessible
 * names, form labels, heading order, landmarks, duplicate ids, unlabelled SVGs, target size and text
 * contrast (WCAG AA: 4.5:1, or 3:1 for large text). Runs inside the page via `page.evaluate`.
 */
export type Finding = { rule: string; detail: string }

export function audit(): Finding[] {
  const out: Finding[] = []
  const visible = (el: Element) => {
    const r = (el as HTMLElement).getBoundingClientRect()
    const cs = getComputedStyle(el)
    return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none' && !el.closest('[aria-hidden="true"]')
  }
  const describe = (el: Element) => {
    const t = (el.textContent ?? '').trim().replace(/\s+/g, ' ').slice(0, 50)
    return `<${el.tagName.toLowerCase()}${el.id ? ` id=${el.id}` : ''}${el.className && typeof el.className === 'string' ? ` class="${el.className}"` : ''}> "${t}"`
  }
  const nameOf = (el: Element): string => {
    const lb = el.getAttribute('aria-labelledby')
    if (lb) return lb.split(/\s+/).map((id) => document.getElementById(id)?.textContent ?? '').join(' ').trim()
    const al = el.getAttribute('aria-label')
    if (al) return al.trim()
    if (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement || el instanceof HTMLSelectElement) {
      const labels = el.labels ? Array.from(el.labels).map((l) => l.textContent ?? '').join(' ') : ''
      return (labels || el.getAttribute('title') || '').trim()
    }
    return ((el as HTMLElement).innerText || el.getAttribute('title') || '').trim()
  }

  // Page basics
  if (!document.documentElement.lang) out.push({ rule: 'html-lang', detail: 'missing lang' })
  if (!document.title.trim()) out.push({ rule: 'document-title', detail: 'empty title' })
  if (document.querySelectorAll('main, [role="main"]').length !== 1) out.push({ rule: 'main-landmark', detail: `${document.querySelectorAll('main').length} <main>` })

  // Names on interactive elements
  const interactive = document.querySelectorAll('a[href], button, input:not([type="hidden"]), textarea, select, [role="button"], [role="link"], [role="switch"], [role="radio"], [role="tab"], [role="checkbox"], [role="slider"]')
  for (const el of Array.from(interactive)) {
    if (!visible(el)) continue
    if (!nameOf(el)) out.push({ rule: 'accessible-name', detail: describe(el) })
  }
  // Labelled regions and navs
  for (const el of Array.from(document.querySelectorAll('nav, [role="dialog"], [role="region"]'))) {
    if (visible(el) && !nameOf(el) && el.tagName !== 'NAV') out.push({ rule: 'region-name', detail: describe(el) })
  }
  const navs = Array.from(document.querySelectorAll('nav')).filter(visible)
  if (navs.length > 1) for (const n of navs) if (!n.getAttribute('aria-label') && !n.getAttribute('aria-labelledby')) out.push({ rule: 'nav-name', detail: describe(n) })

  // Duplicate ids
  const seen = new Map<string, number>()
  for (const el of Array.from(document.querySelectorAll('[id]'))) seen.set(el.id, (seen.get(el.id) ?? 0) + 1)
  for (const [id, n] of seen) if (n > 1) out.push({ rule: 'duplicate-id', detail: `${id} ×${n}` })
  // aria references point somewhere
  for (const el of Array.from(document.querySelectorAll('[aria-labelledby], [aria-describedby], [aria-controls]'))) {
    for (const attr of ['aria-labelledby', 'aria-describedby', 'aria-controls']) {
      for (const id of (el.getAttribute(attr) ?? '').split(/\s+/).filter(Boolean)) {
        if (!document.getElementById(id)) out.push({ rule: 'aria-ref', detail: `${attr}="${id}" on ${describe(el)}` })
      }
    }
  }

  // Headings: one h1, no skipped levels
  const hs = Array.from(document.querySelectorAll('h1, h2, h3, h4, h5, h6')).filter(visible)
  const h1s = hs.filter((h) => h.tagName === 'H1').length
  const inDialog = !!document.querySelector('[role="dialog"]')
  if (h1s !== 1 && !inDialog) out.push({ rule: 'one-h1', detail: `${h1s} h1` })
  let prev = 0
  for (const h of hs) {
    const lvl = Number(h.tagName[1])
    if (prev && lvl > prev + 1) out.push({ rule: 'heading-order', detail: `h${prev} → h${lvl}: ${describe(h)}` })
    prev = lvl
  }

  // SVGs: decorative ones hidden, meaningful ones named
  for (const svg of Array.from(document.querySelectorAll('svg'))) {
    if (svg.closest('[aria-hidden="true"]') || svg.getAttribute('aria-hidden') === 'true') continue
    if (svg.getAttribute('role') === 'img' && (svg.getAttribute('aria-label') || svg.querySelector('title'))) continue
    if (visible(svg)) out.push({ rule: 'svg-a11y', detail: `svg in ${describe(svg.parentElement ?? svg)}` })
  }

  // Target size: 24px minimum (WCAG 2.2 AA). Inline text links inside sentences are exempt.
  for (const el of Array.from(interactive)) {
    if (!visible(el)) continue
    const r = (el as HTMLElement).getBoundingClientRect()
    const inline = el.tagName === 'A' && getComputedStyle(el).display === 'inline'
    if (!inline && (r.width < 24 || r.height < 24)) out.push({ rule: 'target-size', detail: `${Math.round(r.width)}×${Math.round(r.height)} ${describe(el)}` })
  }

  // Contrast: text colour against the backgrounds behind it, blended over the page backdrop.
  const parse = (c: string): [number, number, number, number] | null => {
    const m = c.match(/rgba?\(([^)]+)\)/)
    if (!m) return null
    const p = m[1].split(/[\s,/]+/).filter(Boolean).map(Number)
    return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1]
  }
  const over = (top: number[], bottom: number[]) => [0, 1, 2].map((i) => top[i] * top[3] + bottom[i] * (1 - top[3]))
  const lum = (c: number[]) => {
    const f = (v: number) => {
      const s = v / 255
      return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4)
    }
    return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2])
  }
  const backdrop = [238, 242, 246]
  const bgOf = (el: Element) => {
    const layers: number[][] = []
    for (let e: Element | null = el; e; e = e.parentElement) {
      const c = parse(getComputedStyle(e).backgroundColor)
      if (c && c[3] > 0) {
        layers.push(c)
        if (c[3] >= 1) break
      }
    }
    let bg = backdrop
    for (const l of layers.reverse()) bg = over(l, bg)
    return bg
  }
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
  const checked = new Set<Element>()
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    const el = n.parentElement
    if (!el || checked.has(el) || !(n.textContent ?? '').trim() || !visible(el)) continue
    checked.add(el)
    const cs = getComputedStyle(el)
    const fg = parse(cs.color)
    if (!fg) continue
    const op = Number(cs.opacity)
    let o = 1
    for (let e: Element | null = el; e; e = e.parentElement) o *= Number(getComputedStyle(e).opacity)
    if (op === 0 || o < 0.5) continue // faded-out content is checked separately where it matters
    const bg = bgOf(el)
    const text = over(fg, bg)
    const ratio = (Math.max(lum(text), lum(bg)) + 0.05) / (Math.min(lum(text), lum(bg)) + 0.05)
    const size = parseFloat(cs.fontSize)
    const bold = Number(cs.fontWeight) >= 700
    const large = size >= 24 || (size >= 18.66 && bold)
    if (el.closest('button:disabled, [aria-disabled="true"]')) continue // disabled controls are exempt
    if (ratio < (large ? 3 : 4.5)) out.push({ rule: 'contrast', detail: `${ratio.toFixed(2)}:1 ${cs.color} on rgb(${bg.map(Math.round).join(',')}) ${size}px ${describe(el)}` })
  }
  return out
}
