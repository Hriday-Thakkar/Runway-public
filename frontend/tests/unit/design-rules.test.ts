// Design-rules guard. Fails when code in frontend/src (or index.html, package.json) breaks a rule from
// design/DESIGN.md or design/CLAUDE.md. Part 1 scans the real code. Part 2 tests the checker itself.
//
// If this fails: read the message (file, line, rule, fix) and fix the code. Do NOT widen the allowlist.
// Escape hatch for a real, justified exception: put a comment `design-rules-allow: <reason>` on the line
// (max 5 in the whole codebase).
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join, relative, resolve, sep } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import {
  ALLOW_MARKER,
  MAX_ALLOWS,
  buildAllowlist,
  bannedCategory,
  checkPackageJson,
  checkSource,
  formatViolations,
  type Rule,
  type Violation,
} from './checker.ts'

const FRONTEND = resolve(fileURLToPath(new URL('../../', import.meta.url)))
const DESIGN = resolve(FRONTEND, '../design')
const read = (p: string) => readFileSync(p, 'utf8')

const allowlist = buildAllowlist(read(join(DESIGN, 'tokens/tailwind-theme.css')), read(join(DESIGN, 'DESIGN.md')))

const SCAN_EXT = /\.(ts|tsx|js|jsx|css|svg)$/

function walk(dir: string): string[] {
  const out: string[] = []
  for (const name of readdirSync(dir)) {
    const p = join(dir, name)
    if (statSync(p).isDirectory()) out.push(...walk(p))
    else if (SCAN_EXT.test(name)) out.push(p)
  }
  return out
}

const rel = (p: string) => relative(FRONTEND, p).split(sep).join('/')

const files = [...walk(join(FRONTEND, 'src')), join(FRONTEND, 'index.html')].sort()

// ---------------------------------------------------------------------------
// Part 1: the real code
// ---------------------------------------------------------------------------

describe('design rules: frontend code', () => {
  const violations: Violation[] = []
  let allows = 0
  for (const f of files) {
    const r = checkSource(rel(f), read(f), allowlist)
    violations.push(...r.violations)
    allows += r.allows
  }
  violations.push(...checkPackageJson('package.json', read(join(FRONTEND, 'package.json'))))

  it('scans a real set of files (guard against a vacuous pass)', () => {
    const names = files.map(rel)
    expect(names).toContain('index.html')
    expect(names).toContain('src/styles/base.css')
    expect(names.filter((n) => n.endsWith('.tsx')).length).toBeGreaterThan(5)
    expect(allowlist.size).toBeGreaterThan(20)
  })

  it('has no design-rule violations', () => {
    expect(violations.length, formatViolations(violations)).toBe(0)
  })

  it(`uses at most ${MAX_ALLOWS} "${ALLOW_MARKER}" exceptions`, () => {
    console.log(`design-rules: ${allows} "${ALLOW_MARKER}" exception(s) in use (max ${MAX_ALLOWS})`)
    expect(allows, `Too many "${ALLOW_MARKER}" comments (${allows}). Fix the code instead of adding exceptions.`).toBeLessThanOrEqual(MAX_ALLOWS)
  })
})

// ---------------------------------------------------------------------------
// Part 2: tests of the checker itself
// ---------------------------------------------------------------------------

const run = (file: string, text: string) => checkSource(file, text, allowlist)
const rules = (file: string, text: string): Rule[] => run(file, text).violations.map((v) => v.rule)
const EMOJI = String.fromCodePoint(0x1f600)
const WARNING_SIGN = String.fromCodePoint(0x26a0, 0xfe0f)
const CHECK_MARK = String.fromCodePoint(0x2713)
const ARROWS = String.fromCodePoint(0x2192, 0x2190)

describe('allowlist', () => {
  it('contains every kit colour and white', () => {
    for (const h of ['#0a1317', '#e41e3f', '#0064e0', '#eef2f6', '#b8c0c9', '#fff', '#ffffff', '#FFF']) {
      expect(allowlist.has(h.length === 4 ? '#ffffff' : h.toLowerCase())).toBe(true)
    }
  })
  it('does not contain other colours', () => {
    expect(allowlist.has('#123456')).toBe(false)
    expect(allowlist.has('#ff0000')).toBe(false)
  })
})

describe('checker: a. hex colours', () => {
  it('flags a hex outside the kit, in TSX, CSS and HTML', () => {
    expect(rules('src/a.tsx', `<div style={{ color: '#ff0000' }} />`)).toEqual(['hex-colour'])
    expect(rules('src/a.css', `.x{background:#123456}`)).toEqual(['hex-colour'])
    expect(rules('index.html', `<meta name="theme-color" content="#abcdef">`)).toEqual(['hex-colour'])
  })
  it('flags 3-digit and 8-digit hex, case-insensitive', () => {
    expect(rules('src/a.css', `.x{color:#F0A}`)).toEqual(['hex-colour'])
    expect(rules('src/a.css', `.x{color:#0A131733}`)).toEqual(['hex-colour'])
  })
  it('allows kit colours in any spelling', () => {
    expect(rules('src/a.css', `.x{color:#0A1317;background:#fff;border-color:#FFFFFF;fill:#e41e3f}`)).toEqual([])
  })
  it('flags a bad hex inside components/icons/, allows the logo colours', () => {
    expect(rules('src/components/icons/Icon.tsx', `<circle fill="#ff00ff" />`)).toEqual(['hex-colour'])
    expect(rules('src/components/icons/Icon.tsx', `<circle fill="#0a1317" /><path stroke="#ffffff" />`)).toEqual([])
  })
  it('ignores id selectors, fragments and HTML entities', () => {
    expect(rules('src/a.css', `#root{min-height:100%}`)).toEqual([])
    expect(rules('src/a.tsx', `<a href="#main">x</a> &#123;`)).toEqual([])
  })
  it('reports the line number', () => {
    const r = run('src/a.css', `.a{}\n.b{}\n.c{color:#123456}`)
    expect(r.violations[0].line).toBe(3)
  })
})

describe('checker: b. fonts', () => {
  it('flags non-system font-family in CSS and TS', () => {
    expect(rules('src/a.css', `body{font-family:Inter,sans-serif}`)).toEqual(['font'])
    expect(rules('src/a.css', `body{font-family: 'Geist'}`)).toEqual(['font'])
    expect(rules('src/a.tsx', `<p style={{ fontFamily: 'Georgia, serif' }} />`)).toEqual(['font'])
    expect(rules('src/a.tsx', `<p style={{ fontFamily: "Inter" }} />`)).toEqual(['font'])
  })
  it('allows the variables and inherit', () => {
    expect(rules('src/a.css', `a{font-family:var(--font)} b{font-family: var(--mono);} c{font-family:inherit}`)).toEqual([])
    expect(rules('src/a.tsx', `<p style={{ fontFamily: 'var(--mono)' }} /><i style={{ fontFamily: 'inherit' }} />`)).toEqual([])
  })
  it('checks the font shorthand', () => {
    expect(rules('src/a.css', `a{font:700 14px Arial}`)).toEqual(['font'])
    expect(rules('src/a.css', `a{font:700 14px var(--font)} b{font:inherit}`)).toEqual([])
    expect(rules('src/a.css', `a{font-size:14px;font-weight:700}`)).toEqual([])
  })
  it('flags @font-face and font hosts', () => {
    expect(rules('src/a.css', `@font-face{font-family:var(--font);src:url(x.woff2)}`)).toEqual(['font'])
    expect(rules('src/a.css', `@import url('https://fonts.googleapis.com/css2?family=Inter');`)).toEqual(['font'])
    expect(rules('index.html', `<link href="https://fonts.gstatic.com" rel="preconnect">`)).toEqual(['font'])
  })
  it('flags Tailwind font classes that set a non-system family', () => {
    expect(rules('src/a.tsx', `<p className="font-serif" />`)).toEqual(['font'])
    expect(rules('src/a.tsx', `<p className="font-['Inter']" />`)).toEqual(['font'])
    expect(rules('src/a.tsx', `<p className="font-mono font-[600]" />`)).toEqual([])
  })
})

describe('checker: c. banned packages', () => {
  const bad = [
    'recharts', 'chart.js', 'react-chartjs-2', 'd3', 'd3-scale', 'victory', 'victory-core', '@nivo/bar', 'echarts', 'echarts-for-react',
    'apexcharts', 'react-apexcharts', 'highcharts', 'highcharts-react-official', '@visx/shape', 'visx',
    '@mui/material', '@chakra-ui/react', 'antd', 'react-bootstrap', 'bootstrap', '@mantine/core', 'primereact', '@fluentui/react', 'semantic-ui-react', 'daisyui',
    'lucide-react', 'react-icons', 'react-icons/fa', '@heroicons/react', '@heroicons/react/24/outline', '@fortawesome/react-fontawesome', '@phosphor-icons/react', '@tabler/icons-react', '@radix-ui/react-icons', 'feather-icons',
    'framer-motion', 'motion', 'motion/react', 'react-spring', 'gsap', '@types/d3',
  ]
  it.each(bad)('flags import of %s', (pkg) => {
    expect(rules('src/a.tsx', `import X from '${pkg}'`)).toEqual(['banned-package'])
  })
  it('flags side-effect, dynamic and require imports, and CSS @import/@plugin', () => {
    expect(rules('src/a.ts', `import 'bootstrap/dist/css/bootstrap.css'`)).toEqual(['banned-package'])
    expect(rules('src/a.ts', `const m = await import('recharts')`)).toEqual(['banned-package'])
    expect(rules('src/a.ts', `const m = require('gsap')`)).toEqual(['banned-package'])
    expect(rules('src/a.css', `@plugin "daisyui";`)).toEqual(['banned-package'])
    expect(rules('src/a.ts', `export { Bar } from 'recharts'`)).toEqual(['banned-package'])
  })
  it('allows the stack we use', () => {
    const ok = ['react', 'react-dom/client', 'react-router-dom', '@radix-ui/react-dialog', '@radix-ui/react-tooltip', '@tanstack/react-query', '@/lib/format', '@design/data/demo-data.json', './x', '../y']
    for (const pkg of ok) expect(rules('src/a.tsx', `import X from '${pkg}'`)).toEqual([])
    expect(bannedCategory('motion-utils-not-banned')).toBeNull()
  })
  it('flags banned entries in package.json dependencies and devDependencies', () => {
    const pj = (deps: object, dev: object) => JSON.stringify({ dependencies: deps, devDependencies: dev }, null, 2)
    expect(checkPackageJson('package.json', pj({ recharts: '^2' }, {})).map((v) => v.rule)).toEqual(['banned-package'])
    expect(checkPackageJson('package.json', pj({}, { '@mui/material': '^6', 'lucide-react': '^1' })).length).toBe(2)
    expect(checkPackageJson('package.json', pj({ react: '^19', '@radix-ui/react-tabs': '^1' }, { vitest: '^4' }))).toEqual([])
  })
})

describe('checker: d. emoji', () => {
  it('flags emoji in JSX text and string literals', () => {
    expect(rules('src/a.tsx', `<p>Done ${EMOJI}</p>`)).toEqual(['emoji'])
    expect(rules('src/a.ts', `const s = 'Nice ${EMOJI}'`)).toEqual(['emoji'])
    expect(rules('src/a.tsx', `<p>${WARNING_SIGN} careful</p>`)).toEqual(['emoji'])
  })
  it('allows the typographic characters the kit uses', () => {
    const text = `<p>Mon Dec 7 – Fri · “quote” ‘x’ ${ARROWS} … ${CHECK_MARK} × —</p>`
    expect(rules('src/a.tsx', text)).toEqual([])
  })
})

describe('checker: e. box shadows', () => {
  it('flags other shadows in CSS, TS and Tailwind', () => {
    expect(rules('src/a.css', `.x{box-shadow:0 2px 8px rgba(0,0,0,.3)}`)).toEqual(['box-shadow'])
    expect(rules('src/a.tsx', `<div style={{ boxShadow: '0 10px 30px rgba(0,0,0,.2)' }} />`)).toEqual(['box-shadow'])
    expect(rules('src/a.tsx', `<div className="shadow-lg" />`)).toEqual(['box-shadow'])
    expect(rules('src/a.tsx', `<div className="shadow-[0_0_10px_red]" />`)).toEqual(['box-shadow'])
    expect(rules('src/a.css', `.x{filter:drop-shadow(0 2px 4px #000)}`)).toContain('box-shadow')
  })
  it('flags a bad shadow inside a ternary', () => {
    expect(rules('src/a.tsx', `<div style={{ boxShadow: on ? '0 0 0 3px #fff, 0 0 0 5px #0a1317' : '0 9px 9px red' }} />`)).toEqual(['box-shadow'])
  })
  it('flags a multi-line CSS shadow that is not a token', () => {
    expect(rules('src/a.css', `.x{\n  box-shadow:\n    0 1px 0 rgba(0,0,0,.5),\n    0 4px 8px rgba(0,0,0,.5);\n}`)).toEqual(['box-shadow'])
  })
  it('allows none, tokens and the exact DESIGN.md shadows', () => {
    const good = [
      'none',
      'var(--shadow-glass)',
      'var(--shadow-tooltip)',
      'inset 0 1px 0 rgba(255,255,255,0.95), 0 0 0 1px rgba(10,19,23,0.05), 0 12px 32px -14px rgba(10,19,23,0.14)',
      '0 1px 2px rgba(10,19,23,.06)',
      '0 8px 24px rgba(10,19,23,.25)',
      '0 1px 3px rgba(10,19,23,.25)',
      '0 4px 12px -6px var(--class-stat)',
      '0 0 0 2px #0a1317',
      '0 0 0 2px var(--ink-deep)',
      '0 0 0 3px #fff, 0 0 0 5px #0a1317',
    ]
    for (const g of good) {
      expect(rules('src/a.css', `.x{box-shadow:${g}}`), g).toEqual([])
      expect(rules('src/a.tsx', `<div style={{ boxShadow: '${g}' }} />`), g).toEqual([])
    }
    expect(rules('src/a.tsx', 'const s = { boxShadow: `0 4px 12px -6px ${color}` }')).toEqual([])
    expect(rules('src/a.tsx', `<div className="shadow-glass shadow-tooltip shadow-block" />`)).toEqual([])
  })
})

describe('checker: f. gradients', () => {
  it('flags gradients outside the allowed two', () => {
    expect(rules('src/a.css', `.x{background:linear-gradient(90deg,#fff,#eef2f6)}`)).toEqual(['gradient'])
    expect(rules('src/a.tsx', `<div style={{ background: 'radial-gradient(circle, #fff, #eef2f6)' }} />`)).toEqual(['gradient'])
    expect(rules('src/a.css', `.x{background:conic-gradient(#fff,#eef2f6)}`)).toEqual(['gradient'])
    expect(rules('src/a.tsx', `<div className="bg-gradient-to-r from-ink" />`)).toEqual(['gradient'])
  })
  it('allows the radial backdrop only in base.css', () => {
    const css = `.app{background-image:radial-gradient(55% 45% at 8% 0%,#dce6f4 0%,rgba(238,242,246,0) 70%)}`
    expect(rules('src/styles/base.css', css)).toEqual([])
    expect(rules('src/styles/other.css', css)).toEqual(['gradient'])
    expect(rules('src/styles/base.css', `.x{background:linear-gradient(90deg,#fff,#eef2f6)}`)).toEqual(['gradient'])
  })
  it('allows the calendar event hatch', () => {
    expect(rules('src/a.css', `.event{background-image:repeating-linear-gradient(135deg,rgba(93,108,123,.10) 0 2px,transparent 2px 7px)}`)).toEqual([])
    expect(rules('src/a.css', `.x{background-image:repeating-linear-gradient(45deg,#fff 0 2px,transparent 2px 7px)}`)).toEqual(['gradient'])
  })
})

describe('checker: g. img alt and icon-button labels', () => {
  it('flags <img> without alt, single and multi-line', () => {
    expect(rules('src/a.tsx', `<img src="/x.png" />`)).toEqual(['img-alt'])
    expect(rules('src/a.tsx', `<img\n  src={url}\n  width={20}\n/>`)).toEqual(['img-alt'])
    expect(rules('index.html', `<img src="x.png">`)).toEqual(['img-alt'])
  })
  it('allows <img> with alt, including empty alt', () => {
    expect(rules('src/a.tsx', `<img src="/x.png" alt="Chart of weeks" /><img src="/y.png" alt="" />`)).toEqual([])
    expect(rules('src/a.tsx', `<img\n  src={url}\n  alt={name}\n/>`)).toEqual([])
  })
  it('flags class iconbtn without aria-label', () => {
    expect(rules('src/a.tsx', `<button className="iconbtn" onClick={go}><Icon name="send" /></button>`)).toEqual(['iconbtn-label'])
    expect(rules('src/a.tsx', `<Link to="/x" className="iconbtn">\n  <Icon name="bell" />\n</Link>`)).toEqual(['iconbtn-label'])
  })
  it('allows iconbtn with aria-label or aria-labelledby', () => {
    expect(rules('src/a.tsx', `<button className="iconbtn" aria-label="Send"><Icon name="send" /></button>`)).toEqual([])
    expect(rules('src/a.tsx', `<Link\n  to="/n"\n  className="iconbtn"\n  aria-label={count > 0 ? \`Notifications, \${count} need you\` : 'Notifications'}\n>x</Link>`)).toEqual([])
    expect(rules('src/a.tsx', `<button className="iconbtn" aria-labelledby="lbl" />`)).toEqual([])
  })
  it('does not trip on TS generics or comparisons', () => {
    expect(rules('src/a.tsx', `const [x, setX] = useState<boolean>(false); for (let i = 0; i<n; i++) {}`)).toEqual([])
  })
})

describe('checker: escape hatch', () => {
  it('skips a line that has an allow comment with a reason, and counts it', () => {
    const r = run('src/a.css', `.x{color:#123456} /* ${ALLOW_MARKER}: third-party badge colour */`)
    expect(r.violations).toEqual([])
    expect(r.allows).toBe(1)
  })
  it('also accepts the comment on the line above', () => {
    const r = run('src/a.tsx', `// ${ALLOW_MARKER}: brand colour from the supporter's school\nconst c = '#123456'`)
    expect(r.violations).toEqual([])
  })
  it('does not skip other lines', () => {
    const r = run('src/a.css', `.x{color:#123456} /* ${ALLOW_MARKER}: reason */\n.y{color:#654321}`)
    expect(r.violations.map((v) => v.line)).toEqual([2])
  })
  it('requires a reason', () => {
    const r = run('src/a.css', `.x{color:#123456} /* ${ALLOW_MARKER} */`)
    expect(r.violations.map((v) => v.rule)).toEqual(['allow-reason'])
  })
})

describe('checker: message format', () => {
  it('includes file, line, rule and a fix', () => {
    const out = formatViolations(run('src/a.css', `.x{color:#123456}`).violations)
    expect(out).toContain('src/a.css:1')
    expect(out).toContain('[hex-colour]')
    expect(out).toContain('Fix:')
  })
})
