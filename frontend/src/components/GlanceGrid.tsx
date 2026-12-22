import { Link } from 'react-router-dom'
import type { Glance, GlanceLane, OverlapWord } from '@/data/contract'
import { useClassColor } from '@/data/useClassColor'
import { addDays, clock, dayShort, hourOf, parseLocal, rangeLabel, weekdayMonthDay } from '@/lib/format'

const COL = '230px minmax(0,1fr)'
const pct = (cols: number) => `${(cols / 7) * 100}%`
const tint = (c: string, n: number) => `color-mix(in srgb, ${c} ${n}%, transparent)`

/** Index of a local date in the week (0 = Mon), clamped to -1 / 7 outside it. */
function col(weekStart: string, day: string): number {
  const d = Math.round((parseLocal(day.slice(0, 10)).getTime() - parseLocal(weekStart).getTime()) / 86_400_000)
  return Math.max(-1, Math.min(7, d))
}

/**
 * Prep windows, due tiles, calendar lane and overlap row (DESIGN §4.4). `real` is the view without a
 * what-if: in a preview, a lane whose prep start moved says "was Tue Dec 1", so the change shows even
 * when both starts fall before this week and the bar looks the same.
 */
export function GlanceGrid({ glance, real }: { glance: Glance; real?: Glance }) {
  const realStart = new Map((real && real !== glance ? real.lanes : []).map((l) => [l.assessmentId, l.prepStartsOn]))
  const start = parseLocal(glance.weekStart)
  const days = Array.from({ length: 7 }, (_, i) => addDays(start, i))
  return (
    <section aria-labelledby="h-glance" className="glass" style={{ padding: '20px 20px 24px', overflowX: 'auto' }}>
      <h2 id="h-glance" className="sr-only">Prep windows and due dates</h2>
      <div style={{ minWidth: 1040, display: 'flex', flexDirection: 'column' }}>
        <div aria-hidden="true" style={{ display: 'grid', gridTemplateColumns: COL, gap: 16, alignItems: 'end', paddingBottom: 10, borderBottom: '1px solid rgba(10,19,23,.1)' }}>
          <span className="cap">PREP WINDOW</span>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(7,minmax(0,1fr))' }}>
            {days.map((d) => (
              <span key={d.getDate()} style={{ textAlign: 'center', fontSize: 14, fontWeight: 700, padding: '4px 0', color: 'var(--ink-deep)' }}>
                {dayShort(d)} {d.getDate()}
              </span>
            ))}
          </div>
        </div>

        <ul aria-label="Prep windows" style={{ listStyle: 'none', margin: 0, padding: 0 }}>
          {glance.lanes.map((l) => (
            <Lane key={l.assessmentId} lane={l} weekStart={glance.weekStart} wasStart={realStart.get(l.assessmentId)} />
          ))}
        </ul>

        <CalendarLane glance={glance} />
        <OverlapRow glance={glance} />
      </div>
    </section>
  )
}

function Lane({ lane: l, weekStart, wasStart }: { lane: GlanceLane; weekStart: string; wasStart?: string }) {
  const color = useClassColor()(l.classKey)
  const startCol = Math.max(0, col(weekStart, l.prepStartsOn))
  const dueCol = col(weekStart, l.dueAt)
  const barEnd = l.endsAfterWeek ? 7 : dueCol
  const prepStart = parseLocal(l.prepStartsOn)
  const due = parseLocal(l.dueAt)
  const timed = l.dueAt.includes('T')
  // White fails 4.5:1 on the yellow ECON and green MATH tiles, so those take dark text (A11y pass).
  const darkText = color === 'var(--class-econ)' || color === 'var(--class-math)'
  // A one-day bar is about 120px wide: too narrow for "← since Fri" and the full name, which the lane's left
  // column already shows. It reads "← since Fri prep" or "prep" instead (QA1), and its name says the rest.
  const moved = wasStart && wasStart !== l.prepStartsOn ? weekdayMonthDay(parseLocal(wasStart)) : null
  const narrow = barEnd - startCol <= 1
  const since = l.startedBeforeWeek ? `Since ${dayShort(prepStart)}, ` : ''
  const barName = narrow
    ? `${l.startedBeforeWeek ? `Since ${dayShort(prepStart)} prep` : 'Prep'}, ${l.name}`
    : `${since}${l.name} prep${l.endsAfterWeek ? `, due ${weekdayMonthDay(due)}` : ''}`
  return (
    <li style={{ display: 'grid', gridTemplateColumns: COL, gap: 16, alignItems: 'center', padding: '8px 0', borderBottom: '1px solid rgba(10,19,23,.05)' }}>
      <span style={{ display: 'flex', flexDirection: 'column', lineHeight: 1.3, minWidth: 0 }}>
        <span style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 15, fontWeight: 600, color: 'var(--ink-deep)' }}>
          <span className="dot" aria-hidden="true" style={{ background: color }} />
          {l.name}
        </span>
        <span style={{ fontSize: 13, color: moved ? 'var(--ink-deep)' : 'var(--steel)', fontWeight: moved ? 600 : undefined, paddingLeft: 16 }}>
          {l.label} · starts {l.startsAheadDays} {l.startsAheadDays === 1 ? 'day' : 'days'} ahead, {weekdayMonthDay(prepStart)}
          {moved ? ` · was ${moved}` : ''}
        </span>
      </span>
      {/* A 7-column track: the due tile sits in its day column in the flow, so a long real name wraps and the
          row grows to fit it; the prep bar and guides are absolute and stretch with the row. */}
      <div style={{ position: 'relative', minHeight: 52, display: 'grid', gridTemplateColumns: 'repeat(7, minmax(0, 1fr))', alignItems: 'stretch' }}>
        <Guides />
        {barEnd > startCol && (
          <Link
            to={`/plan?item=${encodeURIComponent(l.name)}`}
            className="prepbar"
            aria-label={`${barName}, ${weekdayMonthDay(prepStart)} to ${weekdayMonthDay(addDays(due, -1))}. Show its study blocks in Day by day`}
            style={{
              position: 'absolute', top: 'calc(50% - 20px)', height: 40, left: `calc(${pct(startCol)} + 3px)`, width: `calc(${pct(barEnd - startCol)} - 6px)`,
              borderRadius: 12, background: tint(color, 12), border: `1.5px solid ${tint(color, 50)}`, boxSizing: 'border-box',
              display: 'flex', alignItems: 'center', gap: narrow ? 4 : 8, padding: narrow ? '0 8px' : '0 12px', fontSize: 13, fontWeight: 600, color: 'var(--ink-deep)', overflow: 'hidden',
            }}
          >
            {l.startedBeforeWeek && <span style={{ fontSize: 12, color: 'var(--steel)', whiteSpace: 'nowrap', flex: 'none' }}>← since {dayShort(prepStart)}</span>}{' '}
            <span style={{ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{narrow ? 'prep' : `${l.name} prep`}</span>{' '}
            {l.endsAfterWeek && (
              <span style={{ marginLeft: 'auto', fontSize: 12, color: 'var(--steel)', whiteSpace: 'nowrap', flex: 'none' }}>due {weekdayMonthDay(due)} →</span>
            )}
          </Link>
        )}
        {!l.endsAfterWeek && dueCol >= 0 && (
          <div
            data-due-tile
            style={{
              gridColumn: dueCol + 1, gridRow: 1, position: 'relative', margin: '4px 3px', minHeight: 44, borderRadius: 12,
              background: color, color: darkText ? 'var(--ink-deep)' : '#fff', boxShadow: `0 4px 12px -6px ${color}`,
              display: 'flex', flexDirection: 'column', justifyContent: 'center', padding: '6px 10px', boxSizing: 'border-box', fontSize: 13, lineHeight: 1.2, overflowWrap: 'anywhere',
            }}
          >
            <span style={{ fontWeight: 700 }}>{l.short}</span>
            <span className="sr-only">, {weekdayMonthDay(due)}</span>
            {timed && <span className="num" style={{ fontSize: 12 }}>{shortClock(due)}</span>}
          </div>
        )}
      </div>
    </li>
  )
}

/** 1px day guides behind a lane (DESIGN §4.4). Borders, not a gradient: the guard allows no gradients here. */
function Guides() {
  return (
    <div aria-hidden="true" style={{ position: 'absolute', inset: 0, display: 'grid', gridTemplateColumns: 'repeat(7,minmax(0,1fr))' }}>
      {Array.from({ length: 7 }, (_, i) => (
        <span key={i} style={{ borderLeft: '1px solid rgba(10,19,23,.05)' }} />
      ))}
    </div>
  )
}

/** "10:00 pm" -> "10 pm", "7:15 pm" stays. */
const shortClock = (d: Date) => clock(d).replace(':00 ', ' ')

function CalendarLane({ glance }: { glance: Glance }) {
  return (
    <div style={{ display: 'grid', gridTemplateColumns: COL, gap: 16, alignItems: 'center', padding: '10px 0', borderBottom: '1px solid rgba(10,19,23,.1)' }}>
      <span style={{ display: 'flex', flexDirection: 'column', lineHeight: 1.3 }}>
        <span style={{ fontSize: 15, fontWeight: 600, color: 'var(--ink-deep)' }}>Your calendar</span>
        <span style={{ fontSize: 13, color: 'var(--steel)' }}>Runway plans around these</span>
      </span>
      <ul aria-label="Calendar events" style={{ listStyle: 'none', margin: 0, padding: 0, position: 'relative', height: 40 }}>
        {glance.calendar.map((e) => {
          const c = col(glance.weekStart, e.startsAt)
          const s = hourOf(e.startsAt)
          const t = hourOf(e.endsAt)
          const name = e.title.split(' · ')[0]
          return (
            <li
              key={e.startsAt}
              className="event"
              style={{
                position: 'absolute', top: 6, bottom: 6, left: `calc(${pct(c)} + 3px)`, width: `calc(${pct(1)} - 6px)`,
                display: 'flex', alignItems: 'center', justifyContent: 'center', whiteSpace: 'nowrap', overflow: 'hidden',
              }}
            >
              <span className="sr-only">{dayShort(parseLocal(e.startsAt))}: </span>
              {name} {rangeLabel(s, t)} {t < 12 ? 'am' : 'pm'}
            </li>
          )
        })}
      </ul>
    </div>
  )
}

const BAR: Record<OverlapWord, string> = { Calm: 'var(--busy-normal)', Busy: 'var(--busy-heavy)', Overlap: 'var(--warn)' }
// "Calm" text is steel, not the pale bar colour, so the word stays readable (DESIGN §4.4 note).
const WORD: Record<OverlapWord, string> = { Calm: 'var(--steel)', Busy: 'var(--steel)', Overlap: 'var(--warn-text)' }

function OverlapRow({ glance }: { glance: Glance }) {
  return (
    <div style={{ display: 'grid', gridTemplateColumns: COL, gap: 16, alignItems: 'end', paddingTop: 14 }}>
      <span style={{ display: 'flex', flexDirection: 'column', lineHeight: 1.3 }}>
        <span id="h-overlap" style={{ fontSize: 15, fontWeight: 600, color: 'var(--ink-deep)' }}>Overlap</span>
        <span style={{ fontSize: 13, color: 'var(--steel)' }}>Things running at once</span>
      </span>
      <ul aria-labelledby="h-overlap" style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gridTemplateColumns: 'repeat(7,minmax(0,1fr))', gap: 10, alignItems: 'end', height: 96 }}>
        {glance.overlap.map((o) => (
          <li key={o.date} data-overlap={o.word} style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 6, justifyContent: 'flex-end', height: '100%' }}>
            <span className="sr-only">{weekdayMonthDay(parseLocal(o.date))}: </span>
            <span style={{ fontSize: 12, fontWeight: 700, color: WORD[o.word] }}>{o.word}</span>
            <span aria-hidden="true" className="ovbar" style={{ width: '100%', maxWidth: 56, borderRadius: 10, height: Math.max(6, o.count * 9), background: BAR[o.word] }} />
            <span className="num" style={{ fontSize: 12, color: 'var(--steel)' }}>{o.count} at once</span>
          </li>
        ))}
      </ul>
    </div>
  )
}
