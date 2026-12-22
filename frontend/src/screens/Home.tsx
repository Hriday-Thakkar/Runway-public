import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Badge } from '@/components/ui/Badge'
import { Button, LinkButton } from '@/components/ui/Button'
import { Modal } from '@/components/ui/Modal'
import { QuoteBlock } from '@/components/ui/QuoteBlock'
import { ClassCard } from '@/components/ClassCard'
import { ComingUpRow } from '@/components/ComingUpRow'
import { WeekBars } from '@/components/WeekBars'
import { PageShell } from '@/components/PageShell'
import { useHome } from '@/data/useHome'
import { useDecisions, useNotifications } from '@/data/useNotifications'
import { usePlanWeek } from '@/data/usePlan'
import type { DecisionCard, Home as HomeData } from '@/data/contract'
import { useAction } from '@/lib/useAction'
import { addDays, clock, hourLabel, hourOf, longDate, numberWord, parseLocal, startOfDay, weekName, weekdayMonthDay } from '@/lib/format'
import { usePageTitle } from '@/lib/usePageTitle'
import { answerLine, BASIC_LINE, dateWords, itemShort, revertedLine, whenLabel } from '@/lib/cards'
import { LOCAL_ONLY } from '@/data/mode'

const h2: React.CSSProperties = { margin: 0, fontSize: 22, fontWeight: 600, letterSpacing: '-.4px', color: 'var(--ink-deep)' }
const sub: React.CSSProperties = { fontSize: 14, color: 'var(--steel)' }

export function Home() {
  usePageTitle('Home')
  const q = useHome()
  return (
    <PageShell gap={32}>
      {q.data ? (
        <HomeBody home={q.data} />
      ) : q.isError ? (
        <section className="glass" style={{ padding: 24, display: 'flex', flexDirection: 'column', gap: 12, alignItems: 'flex-start' }}>
          <h1 className="sr-only">Home</h1>
          <p role="alert" style={{ margin: 0, fontSize: 15, color: 'var(--warn-text)' }}>Couldn't load your week. Try again.</p>
          <Button sm onClick={() => void q.refetch()}>Try again</Button>
        </section>
      ) : (
        <div role="status" aria-label="Loading your week" style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <span className="skeleton" style={{ height: 18, width: 260 }} />
          <span className="skeleton" style={{ height: 44, width: '50%' }} />
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(210px,1fr))', gap: 16 }}>
            {[0, 1, 2, 3].map((i) => (
              <div key={i} className="glass" style={{ padding: 22, display: 'flex', flexDirection: 'column', gap: 14 }}>
                <span className="skeleton" style={{ height: 16, width: '50%' }} />
                <span className="skeleton" style={{ height: 40, width: '40%' }} />
                <span className="skeleton" style={{ height: 8 }} />
              </div>
            ))}
          </div>
        </div>
      )}
    </PageShell>
  )
}

function HomeBody({ home }: { home: HomeData }) {
  const today = parseLocal(home.today)
  const inWeek = (d: Date) => d >= startOfDay(today) && d <= addDays(today, 7)
  const focus = home.classes.find((c) => c.key === home.greeting.focusClassKey)
  const due = home.greeting.dueThisWeek
  // Today's next study block that isn't done, from the plan (so Start always opens a block that exists).
  const { data: week } = usePlanWeek()
  const nextBlock = week?.blocks.filter((b) => b.startsAt.startsWith(home.today) && !b.done).sort((a, b) => a.startsAt.localeCompare(b.startsAt))[0]
  const codeOf = (key: string) => home.classes.find((c) => c.key === key)?.code ?? key
  const comingWeeks = home.comingWeeks
    .filter((b) => b.band === 'Heavy' || b.band === 'Crunch')
    .map((b) => `${weekName(b.weekStart, home.today)} ${b.band.toLowerCase()} (${b.summary})`)
    .join(' · ')

  return (
    <>
      <header style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'flex-end', justifyContent: 'space-between', gap: '20px 40px', padding: '20px 8px 0' }}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8, maxWidth: 640 }}>
          <span style={{ fontSize: 14, fontWeight: 700, color: 'var(--steel)' }}>
            {longDate(today)} · Week {home.term.week} of {home.term.weeks}{LOCAL_ONLY ? ' · demo date' : ''}
          </span>
          <h1 className="h1-display">Good morning, {home.greeting.firstName}</h1>
          <p style={{ margin: 0, fontSize: 18, lineHeight: 1.44, color: 'var(--charcoal)' }}>
            {due === 0 ? 'Nothing is due this week.' : due === 1 ? 'One thing is due this week.' : `${numberWord(due)} things are due this week.`}{' '}
            {focus ? `${focus.code} is under its goal, so it gets the most study time.` : home.classes.length ? 'Everything is on track.' : ''}
          </p>
        </div>
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          {nextBlock && (
            <LinkButton to={`/plan?block=${nextBlock.id}`} variant="ink">Start {hourLabel(hourOf(nextBlock.startsAt))} study block</LinkButton>
          )}
          <LinkButton to="/plan" variant="ghost">Open plan</LinkButton>
        </div>
      </header>

      {home.classes.length === 0 && (
        <section className="glass" style={{ padding: 24, display: 'flex', flexDirection: 'column', gap: 12, alignItems: 'flex-start' }}>
          <h2 style={h2}>No classes yet</h2>
          <p style={{ margin: 0, fontSize: 15, color: 'var(--charcoal)' }}>Pair a browser so Runway can read your classes from Canvas. Your plan appears after the first sync.</p>
          <LinkButton to="/connect" variant="ghost">Pair a browser</LinkButton>
        </section>
      )}

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(260px,1fr))', gap: 16 }}>
        <NeedsYouQuestion />
        <div className="glass" style={{ padding: 24, display: 'flex', flexDirection: 'column', justifyContent: 'space-between', gap: 18 }}>
          <div style={{ display: 'flex', flexDirection: 'column' }}>
            <span className="cap">Planned this week</span>
            <span className="num" style={{ fontSize: 40, lineHeight: 1.15, fontWeight: 600, letterSpacing: '-.8px', color: 'var(--ink-deep)' }}>{home.plannedThisWeek.hours} h</span>
            <span style={{ fontSize: 14, color: 'var(--steel)' }}>across {home.plannedThisWeek.classCount} {home.plannedThisWeek.classCount === 1 ? 'class' : 'classes'}</span>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12, borderTop: '1px solid rgba(10,19,23,.08)', paddingTop: 14 }}>
            <Figure value={`${home.plannedThisWeek.onTimePct}%`} label="on time this term" />
            <Figure value={`${home.plannedThisWeek.avgDaysEarly} days`} label="early on average" />
          </div>
        </div>
      </div>

      {home.classes.length > 0 && (
        <section aria-labelledby="h-cls" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          <div style={{ display: 'flex', alignItems: 'baseline', gap: 12, padding: '0 8px' }}>
            <h2 id="h-cls" style={{ ...h2, fontSize: 24 }}>Classes</h2>
            <span style={{ flex: 1 }} />
            <Link to="/classes" className="textlink" style={{ fontSize: 15 }}>See all</Link>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(210px,1fr))', gap: 16 }}>
            {home.classes.map((c) => <ClassCard key={c.key} c={c} />)}
          </div>
        </section>
      )}

      <div className="stack-sm" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(420px,1fr))', gap: 16, alignItems: 'start' }}>
        <section aria-labelledby="h-up" className="glass" style={{ padding: '24px 16px 16px', display: 'flex', flexDirection: 'column', gap: 8, minWidth: 0 }}>
          <div style={{ display: 'flex', alignItems: 'baseline', gap: 12, padding: '0 8px 6px' }}>
            <h2 id="h-up" style={h2}>Coming up</h2>
            <span style={sub}>Next two weeks</span>
          </div>
          {home.comingUp.length === 0 && <p style={{ margin: 0, padding: '0 8px 8px', fontSize: 15, color: 'var(--charcoal)' }}>Nothing is due in the next two weeks.</p>}
          {home.comingUp.map((a) => (
            <ComingUpRow key={a.id} a={a} code={codeOf(a.classKey)} thisWeek={inWeek} />
          ))}
        </section>

        <section aria-labelledby="h-wk" className="glass" style={{ padding: 24, display: 'flex', flexDirection: 'column', gap: 18, minWidth: 0 }}>
          <div style={{ display: 'flex', alignItems: 'baseline', gap: 12 }}>
            <h2 id="h-wk" style={h2}>This week</h2>
            <span style={sub}>Study hours per day</span>
            <span style={{ flex: 1 }} />
            <Link to="/plan" className="textlink" style={{ fontSize: 15 }}>Open week</Link>
          </div>
          <WeekBars days={home.hoursByDay} blocks={week?.blocks ?? []} />
          {(home.plannedAround.length > 0 || comingWeeks) && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 2, borderTop: '1px solid rgba(10,19,23,.08)', paddingTop: 12, fontSize: 14 }}>
              {home.plannedAround.length > 0 && <KV k="Planned around" v={home.plannedAround.join(' · ')} />}
              {comingWeeks && <KV k="Coming weeks" v={comingWeeks} />}
            </div>
          )}
        </section>
      </div>

      <WhatRunwayChanged home={home} />
      <span className="sr-only">{clock(today)} {weekdayMonthDay(today)}</span>
    </>
  )
}

function Figure({ value, label }: { value: string; label: string }) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column' }}>
      <span className="num" style={{ fontSize: 22, fontWeight: 600, color: 'var(--ink-deep)' }}>{value}</span>
      <span style={{ fontSize: 13, color: 'var(--steel)' }}>{label}</span>
    </div>
  )
}

function KV({ k, v }: { k: string; v: string }) {
  return (
    <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, padding: '6px 0' }}>
      <span style={{ color: 'var(--charcoal)' }}>{k}</span>
      <span style={{ color: 'var(--ink-deep)', textAlign: 'right' }}>{v}</span>
    </div>
  )
}

/** The first open (or just answered) question card, from the shared notifications query. */
function useQuestionCard(): DecisionCard | undefined {
  const { data } = useNotifications()
  const all = data ? [...data.needsYou.items, ...data.updates.items] : []
  return all.find((c) => c.kind === 'question')
}

function NeedsYouQuestion() {
  const { decide, reopen } = useDecisions()
  const card = useQuestionCard()
  const pct = Math.round((card?.certainty ?? 0) * 100)
  const item = card?.date?.item ?? card?.title ?? ''
  const fromShort = card ? dateWords(card).fromShort : ''

  const yes = useAction(() => (card ? decide(card.id, 'answer-yes') : undefined))
  const no = useAction(() => (card ? decide(card.id, 'answer-no') : undefined))
  const change = useAction(() => (card ? reopen(card.id) : undefined), 0)

  if (!card) return null
  if (card.state === 'answered') {
    const msg = answerLine(card)
    return (
      <section aria-labelledby="h-q" className="glass" style={{ gridColumn: 'span 2', padding: 24, display: 'flex', flexDirection: 'column', gap: 14, minWidth: 0 }}>
        <h2 id="h-q" className="sr-only">Question about {item}</h2>
        <p style={{ margin: 0, fontSize: 16, color: 'var(--ink-deep)' }} role="status">{msg}</p>
        <div><Button variant="link" disabled={change.busy} onClick={change.fire}>Change answer</Button></div>
      </section>
    )
  }
  return (
    <section aria-labelledby="h-q" className="glass" style={{ gridColumn: 'span 2', padding: 24, display: 'flex', flexDirection: 'column', gap: 14, minWidth: 0 }}>
      <Badge tone="attention" dot="var(--attention)" className="self-start">Needs your answer</Badge>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
        <h2 id="h-q" style={h2}>{card.title}</h2>
        <p style={{ margin: 0, fontSize: 15, color: 'var(--charcoal)' }}>
          The announcement isn't clear. Runway is {pct}% sure, so nothing has changed yet.
        </p>
      </div>
      <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
        <Button variant="ink" busy={yes.busy || no.busy} busyLabel="Saving…" onClick={yes.fire}>Yes, it moved</Button>
        <Button variant="ghost" disabled={yes.busy || no.busy} onClick={no.fire}>{fromShort ? `No, still ${fromShort}` : 'No'}</Button>
        <LinkButton to="/notifications" variant="link">See announcement</LinkButton>
      </div>
      {(yes.error || no.error) && (
        <p style={{ margin: 0, fontSize: 14, color: 'var(--warn-text)' }} role="alert">Couldn't save your answer. Your plan didn't change. Try again.</p>
      )}
    </section>
  )
}

/** The latest change Runway made, with Undo / Revert / Redo, and the "Also today" column. State comes from the
 * notifications query (shared with Notifications and the bell); words come from the Home payload when it has the card. */
function WhatRunwayChanged({ home }: { home: HomeData }) {
  const { decide } = useDecisions()
  const { data: nd } = useNotifications()
  const live = nd ? [...nd.needsYou.items, ...nd.updates.items].find((c) => c.kind === 'change' && (!home.whatChanged || c.id === home.whatChanged.id)) : undefined
  const card = live ?? home.whatChanged ?? undefined
  const words = home.whatChanged && card && home.whatChanged.id === card.id ? home.whatChanged : card
  const question = useQuestionCard()
  const [confirm, setConfirm] = useState(false)

  const undo = useAction(() => (card ? decide(card.id, 'undo') : undefined))
  const redo = useAction(() => (card ? decide(card.id, 'redo') : undefined))
  const revert = useAction(async () => {
    if (card) await decide(card.id, 'revert-date')
    setConfirm(false)
  })

  const also = (
    <>
      {home.alsoToday.map((a) => (
        <AlsoToday key={a.title} dot={a.kind === 'held' ? 'var(--warn)' : 'var(--attention)'} title={a.title.replace(' for review', '')} body={a.kind === 'held' ? 'It had instructions aimed at Runway, so Runway ignored them. Nothing changed.' : a.body} to={a.href} />
      ))}
      {question && question.state !== 'answered' && (
        <AlsoToday dot="var(--attention)" title={`${question.date ? question.date.item.split(' ').slice(0, 2).join(' ') : 'A'} question waiting`} body="Answer it above when you have a second." to="/notifications" />
      )}
    </>
  )
  const hasAlso = home.alsoToday.length > 0 || (question !== undefined && question.state !== 'answered')

  if (!card || !words) {
    if (!hasAlso) return null
    return (
      <section aria-labelledby="h-also" className="glass" style={{ padding: 28, display: 'flex', flexDirection: 'column', gap: 10 }}>
        <h2 id="h-also" className="cap" style={{ margin: 0 }}>Also today</h2>
        {also}
      </section>
    )
  }

  const change = card.state
  const undone = change === 'undone'
  const reverted = change === 'reverted'
  const d = dateWords(card)
  const item = card.date ? itemShort(card.date.item) : null
  const title = !item ? card.title : reverted ? `${item} stays on ${d.from}` : `${item} moved to ${d.to}`
  const code = home.classes.find((c) => c.key === card.classKey)?.code ?? card.classKey
  const when = whenLabel(card.createdAt, home.today).replace(/^Today, /, 'today ')
  const explanation = words.explanation.text ?? BASIC_LINE
  const source = words.quote?.sourceLabel ?? ''

  return (
    <section aria-labelledby="h-ch" className="glass stack-sm" style={{ padding: 28, display: 'grid', gridTemplateColumns: 'minmax(0,1.5fr) minmax(0,1fr)', gap: 28 }}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 14, minWidth: 0 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
          <Badge tone="success">Plan updated</Badge>
          <span style={sub}>{code} · {when}</span>
        </div>
        <h2 id="h-ch" style={{ ...h2, fontSize: 24, lineHeight: 1.25 }}>{title}</h2>
        <p style={{ margin: 0, fontSize: 16, color: undone || reverted ? 'var(--stone)' : 'var(--charcoal)', textDecoration: undone || reverted ? 'line-through' : undefined }}>
          {explanation}
        </p>
        {undone && (
          <p className="well" style={{ margin: 0, padding: '12px 14px', borderRadius: 14, background: 'rgba(10,19,23,.05)', fontSize: 14, color: 'var(--charcoal)' }} role="status">
            Plan undone.{item ? ` ${item} stays on ${d.to}, but your` : ' Your'} prep may not cover the last days before it.
          </p>
        )}
        {reverted && (
          <p className="well" style={{ margin: 0, padding: '12px 14px', borderRadius: 14, background: 'rgba(10,19,23,.05)', fontSize: 14, color: 'var(--charcoal)' }} role="status">
            {revertedLine(item ?? 'The item', d.from)}
          </p>
        )}
        {words.quote && <QuoteBlock source={source}>{words.quote.text}</QuoteBlock>}
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          {change === 'applied' && (
            <>
              <Button variant="ghost" busy={undo.busy} busyLabel="Undoing…" onClick={undo.fire}>Undo plan, keep new date</Button>
              {card.date && <Button variant="link" onClick={() => setConfirm(true)}>Revert the date too…</Button>}
            </>
          )}
          {undone && <Button variant="ghost" busy={redo.busy} busyLabel="Redoing…" onClick={redo.fire}>Redo plan</Button>}
          {reverted && <Button variant="ghost" busy={redo.busy} busyLabel="Redoing…" onClick={redo.fire}>Redo (use {d.toShort} again)</Button>}
        </div>
        {(undo.error || redo.error) && (
          <p style={{ margin: 0, fontSize: 14, color: 'var(--warn-text)' }}>Couldn't change the plan. Your plan didn't change. Try again.</p>
        )}
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 10, minWidth: 0 }}>
        {hasAlso && <span className="cap">Also today</span>}
        {also}
      </div>

      <Modal open={confirm} onOpenChange={setConfirm} title="Keep the old date?" description={`${item ?? 'It'} would go back to ${d.from}, and your plan with it.`}>
        {words.quote && <QuoteBlock source={source}>{words.quote.text}</QuoteBlock>}
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          <Button variant="ink" busy={revert.busy} busyLabel="Reverting…" onClick={revert.fire}>Yes, keep {d.fromShort}</Button>
          <Button variant="ghost" onClick={() => setConfirm(false)}>Keep {d.toShort}</Button>
        </div>
      </Modal>
    </section>
  )
}

function AlsoToday({ dot, title, body, to }: { dot: string; title: string; body: string; to: string }) {
  return (
    <Link to={to} className="row" style={{ display: 'flex', gap: 12, alignItems: 'flex-start', padding: 14, background: 'rgba(255,255,255,.5)', border: '1px solid rgba(10,19,23,.06)', color: 'var(--ink)' }}>
      <span className="dot" style={{ background: dot, marginTop: 7 }} />
      <span style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
        <span style={{ fontSize: 15, fontWeight: 600, color: 'var(--ink-deep)' }}>{title}</span>
        <span style={{ fontSize: 14, color: 'var(--steel)' }}>{body}</span>
      </span>
    </Link>
  )
}
