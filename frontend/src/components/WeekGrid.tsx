import * as Tooltip from '@radix-ui/react-tooltip'
import { Icon } from '@/components/icons/Icon'
import type { PlanBlock, PlanWeek } from '@/data/contract'
import { useClassColor } from '@/data/useClassColor'
import { BASIC_LINE } from '@/lib/cards'
import { blockHeight, blockTop, FIRST_HOUR, HOUR_PX, LAST_HOUR, sessionLabels } from '@/lib/plan'
import { addDays, clock, dayShort, gutterLabel, hourOf, parseLocal, rangeLabel, weekdayMonthDay } from '@/lib/format'

const FIRST = FIRST_HOUR
const LAST = LAST_HOUR
const BODY = (LAST - FIRST) * HOUR_PX // 640

const isoDay = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`

/** Week grid (DESIGN §4.3): 52px gutter + 7 days, 8 am to midnight at 40px per hour. */
/** `focusItem`: an assessment name from At a glance; blocks for anything else fade back. */
export function WeekGrid({ week, today, onOpenBlock, focusItem }: { week: PlanWeek; today: string; onOpenBlock: (b: PlanBlock) => void; focusItem?: string | null }) {
  const start = parseLocal(week.weekStart)
  const days = Array.from({ length: 7 }, (_, i) => addDays(start, i))
  const end = days[6]
  const sessions = sessionLabels(week.blocks)
  const label = `Week grid, ${weekdayMonthDay(start)} to ${weekdayMonthDay(end)}: ${week.blocks.length} study blocks, ${week.events.length} calendar events, ${week.deadlines.length} deadlines`
  return (
    <section aria-label={label} className="glass" style={{ flex: 1, minWidth: 0, padding: '16px 16px 20px', overflowX: 'auto' }}>
      <Tooltip.Provider delayDuration={150}>
        {/* Two grid rows: day headers, then day bodies. The header row grows to its tallest cell, so long
            deadline names wrap inside their chips instead of spilling above the card, and every body still
            starts at the same height as the hour gutter. */}
        <div style={{ display: 'grid', gridTemplateColumns: '52px repeat(7,minmax(104px,1fr))', columnGap: 6, rowGap: 8, minWidth: 820 }}>
          <div style={{ minHeight: 62 }} />
          {days.map((d) => {
            const key = isoDay(d)
            const isToday = key === today.slice(0, 10)
            const dayName = dayShort(d)
            const due = week.deadlines.filter((x) => x.dueAt.startsWith(key))
            return (
              <div key={key} style={{ minHeight: 62, minWidth: 0, display: 'flex', flexDirection: 'column', gap: 4, justifyContent: 'flex-end' }}>
                {due.map((x) => (
                  <span key={x.title} style={{ display: 'block', padding: '4px 8px', borderRadius: 8, background: 'var(--warn-tint)', color: 'var(--warn-text)', fontSize: 12, fontWeight: 700, lineHeight: 1.3, overflowWrap: 'anywhere' }}>
                    Due {clock(parseLocal(x.dueAt))}
                    <br />
                    <span style={{ fontWeight: 600 }}>{x.title}</span>
                  </span>
                ))}
                <span
                  id={`day-${dayName}`}
                  tabIndex={-1}
                  style={
                    isToday
                      ? { fontSize: 13, fontWeight: 700, color: '#fff', background: 'var(--ink-deep)', borderRadius: 100, padding: '3px 10px', alignSelf: 'flex-start' }
                      : { fontSize: 13, fontWeight: 700, color: 'var(--ink-deep)', padding: '3px 0' }
                  }
                >
                  {dayName} {d.getDate()}
                  {isToday && <span className="sr-only">, today</span>}
                </span>
              </div>
            )
          })}
          <div style={{ position: 'relative', height: BODY }} aria-hidden="true">
            {Array.from({ length: (LAST - FIRST) / 2 }, (_, i) => FIRST + i * 2).map((h) => (
              <span key={h} className="num" style={{ position: 'absolute', right: 8, top: (h - FIRST) * HOUR_PX - 8, fontSize: 12, color: 'var(--steel)' }}>
                {gutterLabel(h)}
              </span>
            ))}
          </div>
          {days.map((d) => {
            const key = isoDay(d)
            const isToday = key === today.slice(0, 10)
            const dayName = dayShort(d)
            const blocks = week.blocks.filter((b) => b.startsAt.startsWith(key))
            const events = week.events.filter((e) => e.startsAt.startsWith(key))
            return (
              <div key={key} data-day={dayName} style={{ position: 'relative', height: BODY, minWidth: 0, borderRadius: 12, background: isToday ? 'rgba(255,255,255,.45)' : undefined }}>
                {Array.from({ length: LAST - FIRST - 1 }, (_, i) => FIRST + 1 + i).map((h) => (
                  <span
                    key={h}
                    aria-hidden="true"
                    style={{ position: 'absolute', left: 0, right: 0, top: (h - FIRST) * HOUR_PX, height: 1, background: h % 2 === 0 ? 'rgba(10,19,23,.08)' : 'rgba(10,19,23,.04)' }}
                  />
                ))}
                {events.map((e) => {
                  const s = hourOf(e.startsAt)
                  const t = hourOf(e.endsAt)
                  return (
                    <div
                      key={e.id}
                      className="event"
                      style={{ position: 'absolute', left: 4, right: 4, top: blockTop(s), height: blockHeight(s, t), borderRadius: 10, padding: '6px 8px', boxSizing: 'border-box', fontSize: 12, color: 'var(--steel)', lineHeight: 1.3, overflow: 'hidden' }}
                    >
                      {e.title}
                      <span className="sr-only">, {rangeLabel(s, t)}, from your calendar</span>
                    </div>
                  )
                })}
                {blocks.map((b) => (
                  <Block key={b.id} b={b} session={sessions.get(b.id)} day={weekdayMonthDay(d)} onOpen={() => onOpenBlock(b)} faded={Boolean(focusItem) && b.forItem?.title !== focusItem} />
                ))}
              </div>
            )
          })}
        </div>
      </Tooltip.Provider>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px 18px', marginTop: 14, fontSize: 13, color: 'var(--steel)' }}>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
          <span aria-hidden="true" style={{ width: 14, height: 10, borderRadius: 3, background: '#fff', border: '1px solid rgba(10,19,23,.15)' }} />
          Study block · hover or focus for why
        </span>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
          <span aria-hidden="true" className="event" style={{ width: 14, height: 10, borderRadius: 3 }} />
          Your calendar events
        </span>
      </div>
    </section>
  )
}

function Block({ b, day, onOpen, faded, session }: { b: PlanBlock; day: string; onOpen: () => void; faded?: boolean; session?: { n: number; of: number } }) {
  const color = useClassColor()
  const s = hourOf(b.startsAt)
  const t = hourOf(b.endsAt)
  const range = rangeLabel(s, t)
  const name = `${b.classKey} · ${b.title}`
  // Fit the text to the block (QA1): 12px lines are 15px tall, the time line 16px, padding 12px. Short blocks
  // drop the time line first (it is in the name, the tooltip and the drawer), then clamp the title.
  // A block under 30px (a 30 or 45 minute session) gets 1px padding so its one title line fits.
  const compact = blockHeight(s, t) < 30
  const inner = blockHeight(s, t) - (compact ? 2 : 12)
  const showTime = inner >= 15 + 16
  const lines = Math.max(1, Math.min(3, Math.floor((inner - (showTime ? 16 : 0)) / 15)))
  return (
    <Tooltip.Root>
      <Tooltip.Trigger asChild>
        <button
          type="button"
          className="blk"
          onClick={onOpen}
          aria-label={`${name}, ${b.done ? 'Done · ' : ''}${range}${session ? ` · ${session.n} of ${session.of}` : ''}, ${day}. Open block`}
          style={{
            position: 'absolute', left: 4, right: 4, top: blockTop(s), height: blockHeight(s, t), borderRadius: 10, background: '#fff',
            border: '1px solid rgba(10,19,23,.08)', boxShadow: '0 1px 2px rgba(10,19,23,.06)', padding: compact ? '1px 8px 1px 11px' : '6px 8px 6px 11px', boxSizing: 'border-box',
            textAlign: 'left', font: 'inherit', cursor: 'pointer', display: 'flex', flexDirection: 'column', justifyContent: compact ? 'center' : 'flex-start', alignItems: 'stretch', overflow: 'hidden', opacity: faded ? 0.35 : b.done ? 0.6 : 1,
          }}
        >
          <span aria-hidden="true" style={{ position: 'absolute', left: 0, top: compact ? 2 : 6, bottom: compact ? 2 : 6, width: 3, borderRadius: 3, background: color(b.classKey) }} />
          <span style={{ display: '-webkit-box', WebkitLineClamp: lines, WebkitBoxOrient: 'vertical', overflow: 'hidden', flex: 'none', fontSize: 12, fontWeight: 700, color: 'var(--ink-deep)', lineHeight: compact ? '14px' : '15px', overflowWrap: 'anywhere', textDecoration: b.done ? 'line-through' : undefined }}>{name}</span>{' '}
          <span className="num" hidden={!showTime} style={{ display: showTime ? 'flex' : 'none', alignItems: 'center', gap: 4, fontSize: 12, color: 'var(--steel)', lineHeight: 1.3 }}>
            {b.done && (
              <span style={{ color: 'var(--success)', display: 'inline-flex' }}>
                <Icon name="check" size={12} />
              </span>
            )}
            {b.done ? `Done · ${range}` : range}
            {session && <span> · {session.n} of {session.of}</span>}
          </span>
        </button>
      </Tooltip.Trigger>
      <Tooltip.Portal>
        <Tooltip.Content side="bottom" align="start" sideOffset={6} collisionPadding={12} className="tooltip" style={{ width: 220, zIndex: 5 }}>
          <strong>Why:</strong> {b.why.text ?? BASIC_LINE}
        </Tooltip.Content>
      </Tooltip.Portal>
    </Tooltip.Root>
  )
}
