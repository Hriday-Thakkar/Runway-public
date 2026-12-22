// Static checker for the Runway design rules (design/DESIGN.md, design/CLAUDE.md).
// Pure functions: feed it a file name and its text, get violations back.
// Used by design-rules.test.ts (scans frontend/src) and by that file's self-tests.

export type Rule =
  | 'hex-colour'
  | 'font'
  | 'banned-package'
  | 'emoji'
  | 'box-shadow'
  | 'gradient'
  | 'img-alt'
  | 'iconbtn-label'
  | 'allow-reason'

export type Violation = { file: string; line: number; rule: Rule; message: string; fix: string }

export const ALLOW_MARKER = 'design-rules-allow'
export const MAX_ALLOWS = 5

// ---------------------------------------------------------------------------
// Hex colours
// ---------------------------------------------------------------------------

const HEX_RE = /(?<![&\w#])#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{4}|[0-9a-fA-F]{3})(?![\w-])/g

/** Lower-case and expand to 6 (or 8) digits so #FFF === #ffffff. */
export function normHex(h: string): string {
  let x = h.slice(1).toLowerCase()
  if (x.length === 3 || x.length === 4) x = [...x].map((c) => c + c).join('')
  return '#' + x
}

/** Every hex value in the design tokens and DESIGN.md, plus white. */
export function buildAllowlist(...sources: string[]): Set<string> {
  const set = new Set<string>(['#fff', '#ffffff'].map(normHex))
  for (const s of sources) for (const m of s.matchAll(HEX_RE)) set.add(normHex(m[0]))
  return set
}

// ---------------------------------------------------------------------------
// Fonts
// ---------------------------------------------------------------------------

const FONT_HOST_RE =
  /fonts\.googleapis\.com|fonts\.gstatic\.com|use\.typekit\.net|p\.typekit\.net|fonts\.adobe\.com|fonts\.bunny\.net|use\.fontawesome\.com|kit\.fontawesome\.com|cdnfonts\.com|fonts\.fontshare\.com|api\.fontshare\.com|fontlibrary\.org|fonts\.net/i

const OK_FAMILY = new Set(['var(--font)', 'var(--mono)', 'var(--font-sans)', 'var(--font-mono)', 'inherit'])

function cleanValue(v: string): string {
  return v
    .replace(/!important/gi, '')
    .trim()
    .replace(/^[\s'"`]+|[\s'"`,;]+$/g, '')
    .trim()
    .toLowerCase()
}

function familyOk(v: string): boolean {
  return OK_FAMILY.has(cleanValue(v).replace(/\s+/g, ''))
}

function shorthandOk(v: string): boolean {
  const c = cleanValue(v).replace(/\s+/g, ' ')
  return c === 'inherit' || /var\(--(font|mono|font-sans|font-mono)\)/.test(c)
}

// ---------------------------------------------------------------------------
// Packages
// ---------------------------------------------------------------------------

const BANNED: { category: string; re: RegExp }[] = [
  {
    category: 'chart library (draw charts by hand with divs and CSS)',
    re: /^(recharts|chart\.js|chartjs-.*|react-chartjs-2|d3|d3-.*|victory|victory-.*|@nivo\/.*|echarts|echarts-.*|apexcharts|react-apexcharts|highcharts|highcharts-.*|@visx\/.*|visx|visx-.*)$/,
  },
  {
    category: 'styled UI kit (use Radix primitives plus our tokens)',
    re: /^(@mui\/.*|@chakra-ui\/.*|antd|react-bootstrap|bootstrap|@mantine\/.*|primereact|@fluentui\/.*|semantic-ui-react|daisyui)$/,
  },
  {
    category: 'icon library (use the SVGs in design/icons/ via components/icons/Icon.tsx)',
    re: /^(lucide-react|lucide|react-icons|@heroicons\/.*|@fortawesome\/.*|@phosphor-icons\/.*|@tabler\/.*|@radix-ui\/react-icons|feather-icons|react-feather)$/,
  },
  {
    category: 'animation library (use CSS transitions with the timings in DESIGN.md)',
    re: /^(framer-motion|motion|react-spring|@react-spring\/.*|gsap)$/,
  },
]

function pkgName(spec: string): string | null {
  if (spec.startsWith('.') || spec.startsWith('/') || spec.startsWith('@/') || spec.startsWith('@design/')) return null
  if (spec.startsWith('node:') || spec.startsWith('http')) return null
  const parts = spec.split('/')
  return spec.startsWith('@') ? parts.slice(0, 2).join('/') : parts[0]
}

export function bannedCategory(name: string): string | null {
  const base = name.replace(/^@types\//, '')
  // @types/d3 counts as d3
  for (const b of BANNED) if (b.re.test(base)) return b.category
  return null
}

const IMPORT_RES = [
  /\bfrom\s*(['"])([^'"\n]+)\1/g,
  /\bimport\s*(['"])([^'"\n]+)\1/g,
  /\bimport\s*\(\s*(['"])([^'"\n]+)\1/g,
  /\brequire\s*\(\s*(['"])([^'"\n]+)\1/g,
  /@(?:import|plugin|source)\s+(?:url\()?\s*(['"])([^'"\n]+)\1/g,
]

export function checkPackageJson(file: string, text: string): Violation[] {
  const out: Violation[] = []
  let json: Record<string, unknown>
  try {
    json = JSON.parse(text)
  } catch {
    return out
  }
  const lines = text.split('\n')
  for (const section of ['dependencies', 'devDependencies', 'peerDependencies', 'optionalDependencies']) {
    const deps = json[section]
    if (!deps || typeof deps !== 'object') continue
    for (const name of Object.keys(deps)) {
      const cat = bannedCategory(name)
      if (!cat) continue
      const idx = lines.findIndex((l) => l.includes(`"${name}"`))
      out.push({
        file,
        line: idx + 1,
        rule: 'banned-package',
        message: `"${name}" in ${section} is a ${cat}.`,
        fix: `Remove it from package.json (and run npm install). See "Hard rules" in frontend/CLAUDE.md.`,
      })
    }
  }
  return out
}

// ---------------------------------------------------------------------------
// Emoji
// ---------------------------------------------------------------------------

// Symbols the kit uses that Unicode also lists as pictographic. Allowed when not followed by U+FE0F.
const OK_SYMBOLS = new Set([...'←↑→↓↔↕↖↗↘↙©®™'])
const VS16 = String.fromCodePoint(0xfe0f)
const EMOJI_RE = /\p{Extended_Pictographic}|\p{Regional_Indicator}|\p{Emoji_Modifier}|\u{FE0F}|\u{20E3}/gu

// ---------------------------------------------------------------------------
// Box shadow
// ---------------------------------------------------------------------------

function normShadow(v: string): string {
  return v
    .replace(/!important/gi, '')
    .toLowerCase()
    .replace(/\s+/g, ' ')
    .replace(/\s*,\s*/g, ',')
    .replace(/\(\s+/g, '(')
    .replace(/\s+\)/g, ')')
    .replace(/(?<![\d.])0\.(\d)/g, '.$1')
    .trim()
}

const INK = '(?:#0a1317|var\\(--ink-deep\\))'
const WHITE = '(?:#fff|#ffffff|white)'
const CLASS_COLOR = '(?:var\\(--class-[a-z]+\\)|\\$\\{[^}]+\\}|#(?:0064e0|a121ce|31a24c|5d6c7b|f2a918))'
const SHADOW_OK: RegExp[] = [
  /^none$/,
  // tokens: var(--shadow-glass), var(--shadow-tooltip), var(--shadow-block)
  /^var\(--shadow-[a-z-]+\)(,var\(--shadow-[a-z-]+\))*$/,
  // glass
  /^inset 0 1px 0 rgba\(255,255,255,\.95\),0 0 0 1px rgba\(10,19,23,\.05\),0 12px 32px -14px rgba\(10,19,23,\.14\)$/,
  // week-grid study block
  /^0 1px 2px rgba\(10,19,23,\.06\)$/,
  // tooltip
  /^0 8px 24px rgba\(10,19,23,\.25\)$/,
  // toggle knob
  /^0 1px 3px rgba\(10,19,23,\.25\)$/,
  // due tile (class colour)
  new RegExp(`^0 4px 12px -6px ${CLASS_COLOR}$`),
  // focus ring on week-grid blocks, current step ring
  new RegExp(`^0 0 0 2px ${INK}$`),
  // selected busyness bar
  new RegExp(`^0 0 0 3px ${WHITE},0 0 0 5px ${INK}$`),
]

function shadowOk(v: string): boolean {
  const n = normShadow(v)
  return SHADOW_OK.some((re) => re.test(n))
}

// ---------------------------------------------------------------------------
// Scanning helpers
// ---------------------------------------------------------------------------

function skipString(text: string, i: number): number {
  const q = text[i]
  for (let j = i + 1; j < text.length; j++) {
    if (text[j] === '\\') j++
    else if (text[j] === q) return j
    else if (q !== '`' && text[j] === '\n') return -1
  }
  return -1
}

/** Reads a JS/TS property value starting after the colon. Returns the string literals inside it. */
function readJsValue(text: string, from: number): { literals: string[]; end: number } {
  const literals: string[] = []
  let depth = 0
  let i = from
  for (; i < text.length; i++) {
    const c = text[i]
    if (c === '"' || c === "'" || c === '`') {
      const e = skipString(text, i)
      if (e < 0) break
      literals.push(text.slice(i + 1, e))
      i = e
      continue
    }
    if (c === '(' || c === '[' || c === '{') depth++
    else if (c === ')' || c === ']' || c === '}') {
      if (depth === 0) break
      depth--
    } else if ((c === ',' || c === ';') && depth === 0) break
  }
  return { literals, end: i }
}

/** Reads a CSS declaration value (to ; or }). In TS/TSX files it also stops at a quote, backtick or newline. */
function readCssValue(text: string, from: number, strict: boolean): { value: string; end: number } {
  let depth = 0
  let i = from
  for (; i < text.length; i++) {
    const c = text[i]
    if (c === '(') depth++
    else if (c === ')') depth = Math.max(0, depth - 1)
    else if (depth === 0 && (c === ';' || c === '}')) break
    else if (strict && depth === 0 && (c === '"' || c === "'" || c === '`' || c === '\n')) break
  }
  return { value: text.slice(from, i), end: i }
}

/** Returns the index of the closing > of a JSX/HTML opening tag that starts at `start`, or -1. */
function readTag(text: string, start: number): number {
  let depth = 0
  const limit = Math.min(text.length, start + 4000)
  for (let i = start + 1; i < limit; i++) {
    const c = text[i]
    if (c === '"' || c === "'" || c === '`') {
      const e = skipString(text, i)
      if (e < 0) return -1
      i = e
      continue
    }
    if (c === '{') depth++
    else if (c === '}') {
      depth--
      if (depth < 0) return -1
    } else if (depth === 0) {
      if (c === '>') return i
      if (c === ';' || c === '(' || c === ')') return -1
    }
  }
  return -1
}

// ---------------------------------------------------------------------------
// Main entry
// ---------------------------------------------------------------------------

export type SourceResult = { violations: Violation[]; allows: number }

/**
 * @param file path relative to frontend/, forward slashes ("src/styles/base.css")
 */
export function checkSource(file: string, text: string, allowlist: Set<string>): SourceResult {
  const violations: Violation[] = []
  const lines = text.split('\n')
  const starts: number[] = []
  {
    let p = 0
    for (const l of lines) {
      starts.push(p)
      p += l.length + 1
    }
  }
  const lineOf = (idx: number): number => {
    let lo = 0
    let hi = starts.length - 1
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1
      if (starts[mid] <= idx) lo = mid
      else hi = mid - 1
    }
    return lo + 1
  }

  // Escape hatch
  let allows = 0
  const allowed = new Array<boolean>(lines.length + 2).fill(false)
  const commentOnly = (l: string) => /^\s*(\/\/|\/\*|\*|\{\/\*|<!--)/.test(l)
  lines.forEach((l, i) => {
    if (!l.includes(ALLOW_MARKER)) return
    allows++
    allowed[i + 1] = true
    if (!new RegExp(`${ALLOW_MARKER}:\\s*[^\\s*/>-]`).test(l)) {
      violations.push({
        file,
        line: i + 1,
        rule: 'allow-reason',
        message: `"${ALLOW_MARKER}" needs a reason.`,
        fix: `Write it as "${ALLOW_MARKER}: <why this is safe>", or remove the exception and fix the code.`,
      })
    }
  })

  const add = (startIdx: number, endIdx: number, rule: Rule, message: string, fix: string) => {
    const s = lineOf(startIdx)
    const e = lineOf(Math.max(startIdx, endIdx))
    for (let l = s; l <= e; l++) if (allowed[l]) return
    if (s > 1 && allowed[s - 1] && commentOnly(lines[s - 2])) return
    violations.push({ file, line: s, rule, message, fix })
  }

  const isCss = file.endsWith('.css')
  const isMarkup = file.endsWith('.tsx') || file.endsWith('.jsx') || file.endsWith('.html')
  const isIconFile = /(^|\/)components\/icons\//.test(file)

  // a. hex colours
  for (const m of text.matchAll(HEX_RE)) {
    if (allowlist.has(normHex(m[0]))) continue
    add(
      m.index,
      m.index,
      'hex-colour',
      `${m[0]} is not a colour from the design kit${isIconFile ? ' (icon files may only use kit colours)' : ''}.`,
      'Use a token (var(--ink-deep), var(--steel), var(--warn), ...) from design/tokens/. If a colour is truly missing, extend the closest pattern and add it to design/DESIGN.md first.',
    )
  }

  // b. fonts
  for (const m of text.matchAll(/@font-face/gi)) {
    add(m.index, m.index, 'font', '@font-face loads a custom font.', 'Remove it. Runway uses the system font stack only (var(--font), var(--mono) for admin traces).')
  }
  for (const m of text.matchAll(new RegExp(FONT_HOST_RE.source, 'gi'))) {
    add(m.index, m.index, 'font', `"${m[0]}" is a web font host.`, 'Remove the link or import. Runway uses the system font stack only.')
  }
  for (const m of text.matchAll(/(?<![\w-])font-family\s*:/gi)) {
    const { value, end } = readCssValue(text, m.index + m[0].length, !isCss)
    if (!familyOk(value))
      add(m.index, end, 'font', `font-family "${cleanValue(value)}" is not the system stack.`, 'Use font-family: var(--font) (or var(--mono) for admin traces, or inherit).')
  }
  for (const m of text.matchAll(/(?<![\w-])font\s*:/g)) {
    // CSS shorthand "font:700 14px var(--font)" in CSS, or { font: '...' } in TS.
    if (isCss) {
      const { value, end } = readCssValue(text, m.index + m[0].length, false)
      if (!shorthandOk(value)) add(m.index, end, 'font', `font shorthand "${cleanValue(value)}" has no system font family.`, 'End the shorthand with var(--font) or var(--mono), or use inherit.')
    } else {
      const { literals, end } = readJsValue(text, m.index + m[0].length)
      for (const lit of literals)
        if (!shorthandOk(lit)) add(m.index, end, 'font', `font shorthand "${lit}" has no system font family.`, 'End the shorthand with var(--font) or var(--mono), or use inherit.')
    }
  }
  for (const m of text.matchAll(/\bfontFamily\s*:/g)) {
    const { literals, end } = readJsValue(text, m.index + m[0].length)
    for (const lit of literals) if (!familyOk(lit)) add(m.index, end, 'font', `fontFamily "${lit}" is not the system stack.`, "Use fontFamily: 'var(--font)' (or 'var(--mono)' for admin traces, or 'inherit').")
  }
  for (const m of text.matchAll(/\bfont-(?:\[(?:family-name:|['"])[^\]]*\]|serif)/g)) {
    add(m.index, m.index, 'font', `Tailwind class "${m[0]}" sets a non-system font.`, 'Remove it. Use the default font (inherits var(--font)) or font-mono for admin traces.')
  }

  // c. banned packages
  const seenSpec = new Set<string>()
  for (const re of IMPORT_RES) {
    for (const m of text.matchAll(re)) {
      const name = pkgName(m[2])
      if (!name) continue
      const cat = bannedCategory(name)
      const key = `${m.index}:${name}`
      if (!cat || seenSpec.has(key)) continue
      seenSpec.add(key)
      add(m.index, m.index, 'banned-package', `Import of "${name}", a ${cat}.`, 'Remove the import and build it with the existing components, divs and CSS. See "Hard rules" in frontend/CLAUDE.md.')
    }
  }

  // d. emoji
  let lastEmojiEnd = -1
  for (const m of text.matchAll(EMOJI_RE)) {
    const next = text[m.index + m[0].length]
    if (m[0] === VS16 && m.index === lastEmojiEnd) continue // already reported with its base character
    if (OK_SYMBOLS.has(m[0]) && next !== VS16) continue
    lastEmojiEnd = m.index + m[0].length
    const cp = m[0].codePointAt(0)!.toString(16).toUpperCase()
    add(m.index, m.index, 'emoji', `Emoji or emoji-style character U+${cp} ("${m[0]}").`, 'Remove it. Use an SVG from design/icons/ (via <Icon name="..." />) or plain words. Typographic marks (– · “ ” → … ✓) are fine.')
  }

  // e. box shadows
  const shadowFix =
    'Use var(--shadow-glass | --shadow-tooltip | --shadow-block), the .glass class, or one of the exact shadows listed in DESIGN.md (study block, tooltip, due tile, toggle knob, focus ring, selected bar). Otherwise use none.'
  for (const m of text.matchAll(/(?<![\w-])box-shadow\s*:/gi)) {
    const { value, end } = readCssValue(text, m.index + m[0].length, !isCss)
    if (!shadowOk(value)) add(m.index, end, 'box-shadow', `box-shadow "${cleanValue(value)}" is not a design shadow.`, shadowFix)
  }
  for (const m of text.matchAll(/\bboxShadow\s*:/g)) {
    const { literals, end } = readJsValue(text, m.index + m[0].length)
    for (const lit of literals) if (!shadowOk(lit)) add(m.index, end, 'box-shadow', `boxShadow "${lit}" is not a design shadow.`, shadowFix)
  }
  for (const m of text.matchAll(/\bshadow-\[([^\]]*)\]/g)) {
    const v = m[1].replace(/_/g, ' ')
    if (!shadowOk(v)) add(m.index, m.index, 'box-shadow', `Tailwind class "${m[0]}" is not a design shadow.`, shadowFix)
  }
  for (const m of text.matchAll(/\b(?:shadow-(?:2xs|xs|sm|md|lg|xl|2xl|inner)|drop-shadow(?:-[\w[\]]+)?)\b|(?<![\w-])filter\s*:[^;}\n]*drop-shadow/g)) {
    add(m.index, m.index, 'box-shadow', `"${m[0].trim()}" is a default shadow, not a design shadow.`, shadowFix)
  }

  // f. gradients
  const isBackdropFile = file === 'src/styles/base.css'
  for (const m of text.matchAll(/(repeating-)?(linear|radial|conic)-gradient\s*\(\s*([^),]*)/g)) {
    const repeating = !!m[1]
    const kind = m[2]
    if (kind === 'radial' && !repeating && isBackdropFile) continue
    if (kind === 'linear' && repeating && /^135deg$/i.test(m[3].trim())) continue
    add(
      m.index,
      m.index,
      'gradient',
      `${m[0].trim()}) is a gradient outside the allowed two.`,
      'Gradients are only the three radial washes of the page backdrop in src/styles/base.css and the repeating-linear-gradient(135deg, ...) hatch on calendar events. Use a flat token colour.',
    )
  }
  for (const m of text.matchAll(/\bbg-(?:gradient-to-\w+|linear-[\w[\]]+|radial[\w[\]-]*|conic[\w[\]-]*)/g)) {
    add(m.index, m.index, 'gradient', `Tailwind class "${m[0]}" makes a gradient.`, 'Use a flat token colour (bg-ink-deep, bg-info-tint, ...).')
  }

  // g. accessibility checks on markup
  if (isMarkup) {
    for (const m of text.matchAll(/<([A-Za-z][\w.]*)(?=[\s/>])/g)) {
      const end = readTag(text, m.index)
      if (end < 0) continue
      const tag = text.slice(m.index, end + 1)
      if (m[1] === 'img' && !/\balt\s*=/.test(tag)) {
        add(m.index, end, 'img-alt', '<img> has no alt attribute.', 'Add alt="what the image shows", or alt="" if it is purely decorative. (The design also bans photos and illustrations of people.)')
      }
      if (/\biconbtn\b/.test(tag) && !/\baria-label(?:ledby)?\s*=/.test(tag)) {
        add(m.index, end, 'iconbtn-label', 'Icon-only button (class "iconbtn") has no aria-label.', 'Add aria-label="Notifications" (say what the button does). DESIGN.md section 3.5 and 9.')
      }
    }
  }

  return { violations, allows }
}

export function formatViolations(vs: Violation[]): string {
  return (
    '\n' +
    vs
      .map((v) => `${v.file}:${v.line}  [${v.rule}] ${v.message}\n    Fix: ${v.fix}`)
      .join('\n') +
    '\n'
  )
}
