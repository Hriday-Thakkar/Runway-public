import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { PageShell } from '@/components/PageShell'
import { WeekGrid } from '@/components/WeekGrid'
import { WeekStepper } from '@/components/WeekStepper'
import { BusynessChart } from '@/components/BusynessChart'
import { PlanHistory } from '@/components/PlanHistory'
import { BlockDrawer } from '@/components/BlockDrawer'
import { PlanViewSwitch } from '@/components/PlanViewSwitch'
import { Button } from '@/components/ui/Button'
import { Modal } from '@/components/ui/Modal'
import { SegmentedToggle } from '@/components/ui/Tabs'
import type { PlanWeek } from '@/data/contract'
import { useFreeSlots, usePlanTerm, usePlanVersions, usePlanWeek } from '@/data/usePlan'
import { addDays, clock, mondayOf, monthDay, parseLocal, weekdayMonthDay } from '@/lib/format'
import { whenLabel } from '@/lib/cards'
import { usePageTitle } from '@/lib/usePageTitle'
import { useSession } from '@/data/useSession'

export function Plan() {
  const { today } = useSession()
  usePageTitle('Plan')
  const [params, setParams] = useSearchParams()
  // ?week=YYYY-MM-DD (from the week arrows) shows another week; none means this week.
  const weekParam = params.get('week') ?? undefined
  const { data: week, isLoading, isError, refetch } = usePlanWeek(weekParam)
  const { data: versions } = usePlanVersions()
  const [view, setView] = useState('week')
  // Past changes start closed (QA1): the grid keeps all seven days in view.
  const [historyOpen, setHistoryOpen] = useState(false)
  // ?block=blk_1 (from Home's "Start … study block") opens that block's drawer.
  const [blockId, setBlockId] = useState<string | null>(() => params.get('block'))
  const term = usePlanTerm(view === 'term')
  const day = params.get('day')
  const openBlock = params.get('block')
  const item = params.get('item')

  // ?day=Mon (from Home's week bars): bring that day into view and put focus on its header.
  useEffect(() => {
    if (!week || !day) return
    const el = document.getElementById(`day-${day}`)
    el?.scrollIntoView({ block: 'nearest', inline: 'center' })
    el?.focus({ preventScroll: true })
  }, [week, day])

  // Drop ?block from the URL once read, so closing the drawer (or a reload) doesn't open it again.
  useEffect(() => {
    if (openBlock) setParams((p) => { p.delete('block'); return p }, { replace: true })
  }, [openBlock, setParams])

  // The drawer always shows the latest copy of the block (done state changes while it is open).
  const block = week?.blocks.find((b) => b.id === blockId) ?? null

  return (
    <PageShell>
        <header style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'flex-end', justifyContent: 'space-between', gap: 16, padding: '12px 8px 0' }}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            {week ? <Heading week={week} today={today} /> : <HeadingSkeleton />}
          </div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <PlanViewSwitch current="day" />
            {week && view === 'week' && <WeekStepper weekStart={week.weekStart} today={today} onChange={(w) => setParams(w === mondayOf(today) ? {} : { week: w })} />}
            <SegmentedToggle label="Plan view" value={view} onChange={setView} items={[{ value: 'week', label: 'Week' }, { value: 'term', label: 'Term' }]} />
            <Button aria-expanded={historyOpen} aria-controls={historyOpen ? 'plan-history' : undefined} onClick={() => setHistoryOpen((o) => !o)}>Past changes</Button>
          </div>
          {/* The quiet note has its own full-width row that is always there (QA1), so a skip or restore never
              pushes the grid down or the header controls onto a new row. */}
          <p role="status" style={{ flexBasis: '100%', margin: '-10px 0 0', minHeight: 20, fontSize: 14, lineHeight: '20px', color: 'var(--steel)' }}>{week?.quietNote ?? ''}</p>
        </header>

        {week?.notEverythingFits && view === 'week' && <FitBanner fits={week.notEverythingFits} />}
        {week && item && view === 'week' && <ItemFilter item={item} count={week.blocks.filter((b) => b.forItem?.title === item).length} />}

        <div className="plan-body" style={{ display: 'flex', gap: 20, alignItems: 'flex-start' }}>
          {isLoading ? (
            <GridSkeleton />
          ) : isError || !week ? (
            <div className="glass" style={{ flex: 1, padding: 24, display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
              <p role="alert" style={{ margin: 0, fontSize: 14, color: 'var(--warn-text)' }}>Couldn't load your plan. Try again.</p>
              <Button sm onClick={() => void refetch()}>Try again</Button>
            </div>
          ) : view === 'term' ? (
            term.data ? <BusynessChart term={term.data} /> : <GridSkeleton />
          ) : week.blocks.length === 0 && week.events.length === 0 && week.deadlines.length === 0 ? (
            <EmptyPlan other={week.weekStart !== mondayOf(today)} past={week.weekStart < mondayOf(today)} />
          ) : (
            <WeekGrid week={week} today={today} onOpenBlock={(b) => setBlockId(b.id)} focusItem={item} />
          )}
          {historyOpen && versions && <PlanHistory versions={versions.versions} today={today} onClose={() => setHistoryOpen(false)} />}
        </div>
      <BlockDrawer block={block} today={today} onClose={() => setBlockId(null)} />
    </PageShell>
  )
}

function Heading({ week, today }: { week: PlanWeek; today: string }) {
  const start = parseLocal(week.weekStart)
  const end = addDays(start, 6)
  const updated = parseLocal(week.updatedAt)
  const updatedLabel = week.updatedAt.slice(0, 10) === today.slice(0, 10) ? `today ${clock(updated)}` : whenLabel(week.updatedAt, today)
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
      <span style={{ fontSize: 14, fontWeight: 700, color: 'var(--steel)' }}>
        Plan {week.version} · updated {updatedLabel}
      </span>
      <h1 style={{ margin: 0, fontSize: 36, lineHeight: 1.2, fontWeight: 600, letterSpacing: '-.7px', color: 'var(--ink-deep)' }}>{week.weekStart === mondayOf(today) ? 'This week' : `Week of ${monthDay(start)}`}</h1>
      <span style={{ fontSize: 16, color: 'var(--charcoal)' }}>
        {week.totalHours} h of study, {monthDay(start)} – {monthDay(end)}. {week.bandWord} week.
      </span>
    </div>
  )
}

function FitBanner({ fits }: { fits: NonNullable<PlanWeek['notEverythingFits']> }) {
  const [open, setOpen] = useState(false)
  const slots = useFreeSlots(open)
  // The planner's cut line ends "…your daily limit." when the daily study cap, not a full calendar,
  // caused the cut (engines/planner.py); free hours can't fix that, so the list says so.
  const capped = /your daily limit/.test(fits.cut)
  return (
    <section aria-labelledby="h-fit" className="glass" style={{ padding: '16px 20px', display: 'flex', flexWrap: 'wrap', gap: '10px 16px', alignItems: 'center' }}>
      <span className="dot" aria-hidden="true" style={{ background: 'var(--warn)', width: 10, height: 10 }} />
      <div style={{ flex: '1 1 480px' }}>
        <h2 id="h-fit" style={{ margin: 0, fontSize: 16, fontWeight: 600, color: 'var(--ink-deep)' }}>Not everything fits this week</h2>
        <p style={{ margin: '2px 0 0', fontSize: 14, color: 'var(--charcoal)' }}>
          {[fits.cut && `Cut: ${fits.cut}`, fits.moved && `Moved: ${fits.moved}`].filter(Boolean).join(' ')}
        </p>
      </div>
      <Button sm onClick={() => setOpen(true)}>See free time</Button>
      <Modal
        open={open}
        onOpenChange={setOpen}
        title="Free time this week"
        description={
          capped
            ? "Open hours this week, from your plan and your calendar. The cut work wasn't put here because the days before it is due already have your daily limit of study."
            : 'Open hours this week, from your plan and your calendar.'
        }
      >
        {slots.isLoading || !slots.data ? (
          <div className="skeleton" style={{ height: 120 }} />
        ) : slots.data.slots.length === 0 ? (
          <p className="meta" style={{ margin: 0 }}>No free slots of an hour or more are left this week.</p>
        ) : (
          <ul aria-label="Free slots" style={{ margin: 0, padding: 0, listStyle: 'none', display: 'flex', flexDirection: 'column', gap: 4, maxHeight: 260, overflowY: 'auto', fontSize: 15 }}>
            {slots.data.slots.map((s) => (
              <li key={s.startsAt} className="row" style={{ display: 'flex', justifyContent: 'space-between', gap: 12, padding: '8px 10px' }}>
                <span>{weekdayMonthDay(parseLocal(s.startsAt))}, {clock(parseLocal(s.startsAt))} – {clock(parseLocal(s.endsAt))}</span>
                <span className="num meta">{s.hours} h</span>
              </li>
            ))}
          </ul>
        )}
        <div>
          <Button variant="ink" onClick={() => setOpen(false)}>Done</Button>
        </div>
      </Modal>
    </section>
  )
}

/** `?item=` from a prep bar in At a glance: say what the grid is showing, with a way back to all blocks. */
function ItemFilter({ item, count }: { item: string; count: number }) {
  return (
    <p role="status" style={{ margin: '-12px 0 0', padding: '0 8px', fontSize: 14, color: 'var(--steel)', display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '0 4px' }}>
      {count > 0
        ? `Showing ${count} study ${count === 1 ? 'block' : 'blocks'} for ${item}. Others are faded.`
        : `No study blocks for ${item} this week. Its prep starts in a later week.`}
      <Link to="/plan" className="pill p-link sm">Show all blocks</Link>
    </p>
  )
}

function EmptyPlan({ other, past }: { other: boolean; past: boolean }) {
  return (
    <div className="glass" style={{ flex: 1, padding: '40px 28px', textAlign: 'center' }}>
      <p className="meta" style={{ margin: 0 }}>{past ? 'This week is over. Runway plans study time ahead, so nothing is planned here.' : other ? 'Nothing is planned for this week.' : 'Runway is reading your classes. Your plan will appear here.'}</p>
    </div>
  )
}

function HeadingSkeleton() {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8, width: 360 }}>
      <h1 className="sr-only">This week</h1>
      <div aria-hidden="true" className="skeleton" style={{ height: 16, width: '60%' }} />
      <div aria-hidden="true" className="skeleton" style={{ height: 40, width: '50%' }} />
      <div aria-hidden="true" className="skeleton" style={{ height: 18 }} />
    </div>
  )
}

/** Loading: grid-shaped skeleton, no spinner. */
function GridSkeleton() {
  return (
    <div role="status" aria-label="Loading your plan" aria-busy="true" className="glass" style={{ flex: 1, padding: '16px 16px 20px', display: 'grid', gridTemplateColumns: '52px repeat(7,minmax(0,1fr))', gap: 6 }}>
      <div />
      {Array.from({ length: 7 }, (_, i) => (
        <div key={i} style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          <div className="skeleton" style={{ height: 20, width: '60%', marginTop: 42 }} />
          <div className="skeleton" style={{ height: 76, marginTop: 40 + (i % 3) * 30 }} />
          <div className="skeleton" style={{ height: 56, marginTop: 60 }} />
        </div>
      ))}
    </div>
  )
}
