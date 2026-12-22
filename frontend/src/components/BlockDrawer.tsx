import { useState } from 'react'
import { Button } from '@/components/ui/Button'
import { Drawer } from '@/components/ui/Drawer'
import { ApiFailure } from '@/data/api'
import type { FreeSlotsResponse, PlanBlock } from '@/data/contract'
import { useClassColor } from '@/data/useClassColor'
import { useFreeSlots, usePlanActions } from '@/data/usePlan'
import { BASIC_LINE } from '@/lib/cards'
import { clock, hours, isoDate, mondayOf, parseLocal, weekdayMonthDay } from '@/lib/format'
import { useAction } from '@/lib/useAction'

const errLine: React.CSSProperties = { margin: 0, fontSize: 14, color: 'var(--warn-text)' }

/** Study block drawer (INTERACTIONS 04): what to study, linked material, Mark done, Skip and re-plan, Pick a time. */
export function BlockDrawer({ block, today, onClose }: { block: PlanBlock | null; today: string; onClose: () => void }) {
  return (
    <Drawer open={block !== null} onOpenChange={(o) => !o && onClose()} title={block ? `${block.classKey} · ${block.title}` : ''}>
      {block && <Body block={block} today={today} onClose={onClose} />}
    </Drawer>
  )
}

function Body({ block, today, onClose }: { block: PlanBlock; today: string; onClose: () => void }) {
  const { done, skip } = usePlanActions()
  const color = useClassColor()
  const toggle = useAction(() => done(block.id, !block.done))
  const skipIt = useAction(async () => {
    await skip(block.id)
    onClose()
  })
  const [picking, setPicking] = useState(false)
  const start = parseLocal(block.startsAt)
  const busy = toggle.busy || skipIt.busy
  // Guards (QA1 M1, M2; the same rules as the plan API): a block on a later day can't be marked done yet, and a
  // done block can't be skipped (skipping deleted the record of the work). Undo it first.
  const later = !block.done && block.startsAt.slice(0, 10) > today.slice(0, 10)
  const noteId = `blk-note-${block.id}`
  return (
    <>
      <p className="meta" style={{ margin: 0, display: 'flex', alignItems: 'center', gap: 8 }}>
        <span className="dot" aria-hidden="true" style={{ background: color(block.classKey) }} />
        {weekdayMonthDay(start)}, {clock(start)} – {clock(parseLocal(block.endsAt))}
        {block.done && ' · Done'}
      </p>
      <section aria-labelledby="h-study" style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
        <h3 id="h-study" className="cap" style={{ margin: 0 }}>What to study</h3>
        <p style={{ margin: 0, fontSize: 15, color: 'var(--ink)' }}>
          {block.study ?? block.title}
          {block.forItem && (
            <>
              {' '}for {block.forItem.title}, due {weekdayMonthDay(parseLocal(block.forItem.dueAt))}
              {block.forItem.dueAt.includes('T') ? ` at ${clock(parseLocal(block.forItem.dueAt))}` : ''}.
            </>
          )}
        </p>
      </section>
      <section aria-labelledby="h-why" style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
        <h3 id="h-why" className="cap" style={{ margin: 0 }}>Why it's here</h3>
        <p style={{ margin: 0, fontSize: 15, color: 'var(--ink)' }}>{block.why.text ?? BASIC_LINE}</p>
      </section>
      {block.material && block.material.length > 0 && (
        <section aria-labelledby="h-mat" style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          <h3 id="h-mat" className="cap" style={{ margin: 0 }}>Linked material</h3>
          <ul style={{ margin: 0, paddingLeft: 18, fontSize: 15 }}>
            {block.material.map((m) => <li key={m.id}>{m.label}</li>)}
          </ul>
        </section>
      )}
      <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
        <Button variant="ink" busy={toggle.busy} busyLabel={block.done ? 'Saving…' : 'Marking…'} disabled={busy || later} aria-describedby={later ? noteId : undefined} onClick={toggle.fire}>
          {block.done ? 'Mark not done' : 'Mark done'}
        </Button>
        {!block.done && <Button busy={skipIt.busy} busyLabel="Re-planning…" disabled={busy} onClick={skipIt.fire}>Skip and re-plan</Button>}
        {!block.done && (
          <Button disabled={busy} aria-expanded={picking} aria-controls={picking ? `pick-${block.id}` : undefined} onClick={() => setPicking((p) => !p)}>
            Pick a time
          </Button>
        )}
      </div>
      {picking && !block.done && <TimePicker block={block} today={today} onMoved={onClose} />}
      {later && <p id={noteId} className="meta" style={{ margin: 0 }}>You can mark it done on {weekdayMonthDay(start)}.</p>}
      {block.done && <p className="meta" style={{ margin: 0 }}>Done blocks stay in your plan. Mark it not done to skip it.</p>}
      {toggle.error && <p role="alert" style={errLine}>Couldn't mark the block. Your plan didn't change. Try again.</p>}
      {skipIt.error && <p role="alert" style={errLine}>Couldn't re-plan. Your plan didn't change. Try again.</p>}
    </>
  )
}

/** Start times every hour inside each free slot where the whole block fits and ends by the due time. */
function startTimes(block: PlanBlock, slots: FreeSlotsResponse['slots'], today: string): { at: string; when: Date }[] {
  const mins = (parseLocal(block.endsAt).getTime() - parseLocal(block.startsAt).getTime()) / 60_000
  const dueAt = block.forItem?.dueAt
  const due = dueAt ? parseLocal(dueAt.includes('T') ? dueAt : `${dueAt}T23:59`) : null
  // Times that already passed can't be picked; the demo's "today" is not the real one, so it uses the start of its day.
  const now = new Date()
  const cutoff = isoDate(now) === today.slice(0, 10) ? now : parseLocal(today.slice(0, 10))
  const out: { at: string; when: Date }[] = []
  for (const s of slots) {
    const from = parseLocal(s.startsAt)
    const to = parseLocal(s.endsAt)
    const offset = s.startsAt.length > 19 ? s.startsAt.slice(19) : ''
    for (let t = new Date(from); t.getTime() + mins * 60_000 <= to.getTime(); t = new Date(t.getTime() + 3_600_000)) {
      const end = new Date(t.getTime() + mins * 60_000)
      if (t <= cutoff || (due && end > due)) continue
      const at = `${isoDate(t)}T${String(t.getHours()).padStart(2, '0')}:${String(t.getMinutes()).padStart(2, '0')}:00${offset}`
      out.push({ at, when: t })
    }
  }
  return out
}

/**
 * "Pick a time" (DESIGN §3.61): the block's week's free slots as start times that fit the whole block and end by
 * its due time, grouped by day. Choosing one moves the block (`POST /api/plan/blocks/{id}/move`); the API still
 * checks the daily study limit and says so in plain words if the time is refused.
 */
function TimePicker({ block, today, onMoved }: { block: PlanBlock; today: string; onMoved: () => void }) {
  const { move } = usePlanActions()
  const slots = useFreeSlots(true, mondayOf(block.startsAt.slice(0, 10)))
  const [busyAt, setBusyAt] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const len = (parseLocal(block.endsAt).getTime() - parseLocal(block.startsAt).getTime()) / 3_600_000
  const pick = async (at: string) => {
    if (busyAt) return
    setBusyAt(at)
    setError(null)
    try {
      await move(block.id, at)
      onMoved()
    } catch (e) {
      setError(e instanceof ApiFailure && e.status === 409 ? `${e.message} Pick another time.` : "Couldn't move the block. Your plan didn't change. Try again.")
      setBusyAt(null)
    }
  }
  const times = slots.data ? startTimes(block, slots.data.slots, today) : []
  const days = [...new Set(times.map((t) => isoDate(t.when)))]
  return (
    <section id={`pick-${block.id}`} aria-labelledby={`h-pick-${block.id}`} style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      <h3 id={`h-pick-${block.id}`} className="cap" style={{ margin: 0 }}>Pick a new time</h3>
      {slots.isLoading || !slots.data ? (
        <div className="skeleton" style={{ height: 80 }} />
      ) : times.length === 0 ? (
        <p className="meta" style={{ margin: 0 }}>No free {hours(len)} is left before it's due this week. Skip and re-plan looks further ahead.</p>
      ) : (
        <>
          <p className="meta" style={{ margin: 0 }}>Free times this week that fit {hours(len)} and end before it's due.</p>
          {days.map((d) => (
            <div key={d} role="group" aria-label={weekdayMonthDay(parseLocal(d))} style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
              <span style={{ fontSize: 14, fontWeight: 600, color: 'var(--ink-deep)' }}>{weekdayMonthDay(parseLocal(d))}</span>
              <span style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                {times.filter((t) => isoDate(t.when) === d).slice(0, 8).map((t) => (
                  <Button
                    key={t.at}
                    sm
                    busy={busyAt === t.at}
                    busyLabel="Moving…"
                    disabled={busyAt !== null}
                    aria-label={`Move to ${weekdayMonthDay(t.when)} at ${clock(t.when)}`}
                    onClick={() => pick(t.at)}
                  >
                    {clock(t.when)}
                  </Button>
                ))}
              </span>
            </div>
          ))}
        </>
      )}
      {error && <p role="alert" style={errLine}>{error}</p>}
    </section>
  )
}
