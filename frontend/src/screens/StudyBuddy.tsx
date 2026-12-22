import { useEffect, useId, useRef, useState, type FormEvent } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { PageShell } from '@/components/PageShell'
import { Button } from '@/components/ui/Button'
import { Icon } from '@/components/icons/Icon'
import type { BuddyBlockStep, BuddyProposal, DecisionCard } from '@/data/contract'
import { applyBuddyBlocks, applyBuddyProposal, sendBuddyMessage, undoBuddyBlocks } from '@/data/buddy'
import { DEMO } from '@/data/mode'
import { useDecisions } from '@/data/useNotifications'
import { clock, parseLocal, weekdayMonthDay } from '@/lib/format'
import { useAction } from '@/lib/useAction'
import { usePageTitle } from '@/lib/usePageTitle'

// 06 Study Buddy, narrow build (Dec 9): the student corrects an item Runway read from Canvas (cancelled,
// only a placeholder, or moved). The server's model reads which item is meant and code checks it;
// nothing changes until Apply, and Apply makes an ordinary change card that Undo puts back.

const INTRO =
  'Tell Runway when something it read from Canvas is wrong, when you have finished something, or when you want study blocks added or removed. Not shared with instructors or your school.'
const UNAVAILABLE = 'Study Buddy needs a moment. Try again shortly.'
/** Chips start a sentence in the composer; the student finishes it with the item's name. */
const STARTERS = ['Cancelled: ', 'Only a placeholder: ', 'Moved: ', 'Done: ', 'Remove study blocks: ', 'Add study time: ']

type Status = 'open' | 'applied' | 'cancelled' | 'undone'
type Msg =
  | { id: number; who: 'you'; text: string }
  | { id: number; who: 'buddy'; text: string; said: string; proposals: BuddyProposal[]; status: Status; card?: DecisionCard; note?: string; undoSteps?: BuddyBlockStep[] }
  | { id: number; who: 'error'; text: string }

const bubbleYou = {
  alignSelf: 'flex-end',
  maxWidth: '75%',
  background: 'var(--ink-deep)',
  color: '#fff',
  fontSize: 16,
  lineHeight: 1.45,
  borderRadius: '22px 22px 6px 22px',
  padding: '12px 18px',
  overflowWrap: 'anywhere',
} as const
const bubbleBuddy = {
  alignSelf: 'flex-start',
  maxWidth: '88%',
  borderRadius: '22px 22px 22px 6px',
  padding: '20px 22px',
  display: 'flex',
  flexDirection: 'column',
  gap: 14,
} as const
const body = { margin: 0, fontSize: 16, lineHeight: 1.5, color: 'var(--ink)' } as const
const errLine = { margin: 0, fontSize: 14, color: 'var(--warn-text)' } as const

const when = (iso: string) => {
  const d = parseLocal(iso)
  return `${weekdayMonthDay(d)}, ${clock(d)}`
}

function change(p: BuddyProposal): string {
  if (p.kind === 'remove_blocks') return p.blocks.map((b) => `${when(b.start)}–${clock(parseLocal(b.end))}`).join(' · ')
  if (p.kind === 'add_block' && p.start && p.minutes) {
    const end = new Date(parseLocal(p.start).getTime() + p.minutes * 60000)
    return `${when(p.start)}–${clock(end)}`
  }
  if (p.kind === 'completion') return p.dueAt ? `Done (was due ${when(p.dueAt)})` : 'Done'
  if (p.kind === 'date_change' && p.newDue) return p.dueAt ? `${when(p.dueAt)} → ${when(p.newDue)}` : `Due ${when(p.newDue)}`
  return p.dueAt ? `Cancelled (was due ${when(p.dueAt)})` : 'Cancelled'
}

export function StudyBuddy() {
  usePageTitle('Study Buddy')
  const [msgs, setMsgs] = useState<Msg[]>([])
  const [text, setText] = useState('')
  const [sending, setSending] = useState(false)
  const next = useRef(1)
  const input = useRef<HTMLInputElement>(null)
  const end = useRef<HTMLDivElement>(null)
  const inputId = useId()

  useEffect(() => {
    if (msgs.length) end.current?.scrollIntoView?.({ block: 'end', behavior: 'smooth' })
  }, [msgs.length])

  const update = (id: number, patch: Partial<Extract<Msg, { who: 'buddy' }>>) =>
    setMsgs((all) => all.map((m) => (m.id === id && m.who === 'buddy' ? { ...m, ...patch } : m)))

  async function send(e?: FormEvent) {
    e?.preventDefault()
    const said = text.trim()
    if (!said || sending) return
    setText('')
    setSending(true)
    setMsgs((all) => [...all, { id: next.current++, who: 'you', text: said }])
    try {
      const r = await sendBuddyMessage(said)
      setMsgs((all) => [...all, { id: next.current++, who: 'buddy', text: r.reply, said, proposals: r.proposals, status: 'open' }])
    } catch {
      setMsgs((all) => [...all, { id: next.current++, who: 'error', text: UNAVAILABLE }])
      setText(said)
    } finally {
      setSending(false)
      input.current?.focus()
    }
  }

  function start(starter: string) {
    setText(starter)
    input.current?.focus()
  }

  return (
    <PageShell>
      <div style={{ maxWidth: 860, width: '100%', margin: '0 auto' }}>
        <header style={{ padding: '12px 8px 0' }}>
          <h1 className="h1" style={{ margin: 0, fontSize: 36, lineHeight: 1.2, fontWeight: 600, letterSpacing: '-.7px', color: 'var(--ink-deep)' }}>
            Study Buddy
          </h1>
          <p className="sub" style={{ margin: '6px 0 0', fontSize: 16, color: 'var(--steel)' }}>{INTRO}</p>
        </header>

        <div role="log" aria-live="polite" aria-label="Conversation" style={{ display: 'flex', flexDirection: 'column', gap: 16, marginTop: 28 }}>
          {msgs.map((m) =>
            m.who === 'you' ? (
              <p key={m.id} style={{ ...bubbleYou, margin: 0 }}>
                {m.text}
              </p>
            ) : m.who === 'error' ? (
              <div key={m.id} className="glass" style={bubbleBuddy}>
                <p style={errLine} role="alert">{m.text}</p>
              </div>
            ) : (
              <BuddyBubble key={m.id} msg={m} onChange={(patch) => update(m.id, patch)} />
            ),
          )}
          {sending && (
            <div className="glass" style={bubbleBuddy}>
              <p className="meta" style={{ margin: 0 }} role="status">Reading your message…</p>
            </div>
          )}
          <div ref={end} />
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 10, marginTop: 24 }}>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            {STARTERS.map((s) => (
              <Button key={s} variant="ghost" sm onClick={() => start(s)}>
                {s.replace(/: $/, '')}
              </Button>
            ))}
          </div>
          <form className="glass" onSubmit={send} style={{ borderRadius: 100, display: 'flex', alignItems: 'center', gap: 8, padding: '6px 6px 6px 22px' }}>
            <label htmlFor={inputId} style={{ position: 'absolute', width: 1, height: 1, overflow: 'hidden', clip: 'rect(0 0 0 0)' }}>
              Message Study Buddy
            </label>
            <input
              id={inputId}
              ref={input}
              type="text"
              value={text}
              maxLength={500}
              onChange={(e) => setText(e.target.value)}
              placeholder="For example: LIS Exam 2 was cancelled, or add 2 hours for STAT 301 on Dec 10"
              style={{ flex: 1, minWidth: 0, height: 44, border: 0, background: 'transparent', font: 'inherit', fontSize: 16, color: 'var(--ink)', outline: 'none' }}
            />
            <button type="submit" className="iconbtn" aria-label="Send" disabled={sending || !text.trim()} style={{ background: 'var(--ink-deep)', color: '#fff', borderColor: 'var(--ink-deep)' }}>
              <Icon name="arrow-up" size={18} />
            </button>
          </form>
        </div>
      </div>
    </PageShell>
  )
}

function BuddyBubble({ msg, onChange }: { msg: Extract<Msg, { who: 'buddy' }>; onChange: (patch: Partial<Extract<Msg, { who: 'buddy' }>>) => void }) {
  const qc = useQueryClient()
  const { decide } = useDecisions()
  const [chosen, setChosen] = useState<BuddyProposal | null>(msg.proposals.length === 1 ? msg.proposals[0] : null)

  const refresh = () => Promise.all(['notifications', ...(DEMO ? [] : ['plan', 'home', 'me'])].map((k) => qc.invalidateQueries({ queryKey: [k] })))
  const isBlocks = (p: BuddyProposal | null) => p?.kind === 'remove_blocks' || p?.kind === 'add_block'
  const apply = useAction(async () => {
    if (!chosen) return
    if (isBlocks(chosen)) {
      const out = await applyBuddyBlocks(chosen)
      onChange({ status: 'applied', note: out.note, undoSteps: out.undo })
    } else {
      const card = await applyBuddyProposal(chosen, msg.said)
      onChange({ status: 'applied', card })
    }
    await refresh()
  })
  const undo = useAction(async () => {
    if (msg.undoSteps) {
      await undoBuddyBlocks(msg.undoSteps)
      onChange({ status: 'undone' })
      await refresh()
      return
    }
    if (!msg.card) return
    await decide(msg.card.id, 'revert-date')
    onChange({ status: 'undone' })
  })

  const several = msg.proposals.length > 1
  return (
    <div className="glass" style={bubbleBuddy}>
      {/* The question and "Nothing changes until you press Apply" are only true while it is open. */}
      {(msg.status === 'open' || msg.proposals.length === 0) && <p style={body}>{msg.text}</p>}

      {msg.proposals.length > 0 && msg.status === 'open' && (
        <>
          <ul style={{ listStyle: 'none', margin: 0, padding: '14px 18px', borderRadius: 16, background: 'rgba(255,255,255,.6)', border: '1px solid rgba(10,19,23,.08)', display: 'flex', flexDirection: 'column', gap: 10 }}>
            {msg.proposals.map((p) => (
              <li key={p.assessmentId} style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap', justifyContent: 'space-between' }}>
                <span style={{ fontSize: 15, fontWeight: 600, color: 'var(--ink-deep)' }}>{p.item}</span>
                <span style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                  <span className="num" style={{ fontSize: 14, color: 'var(--steel)' }}>{change(p)}</span>
                  {several && (
                    <Button variant="ghost" sm aria-pressed={chosen?.assessmentId === p.assessmentId} onClick={() => setChosen(p)}>
                      {chosen?.assessmentId === p.assessmentId ? 'Chosen' : 'This one'}
                    </Button>
                  )}
                </span>
              </li>
            ))}
          </ul>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <Button variant="ink" busy={apply.busy} busyLabel="Applying…" disabled={!chosen} onClick={apply.fire}>
              Apply
            </Button>
            <Button variant="ghost" disabled={apply.busy} onClick={() => onChange({ status: 'cancelled' })}>
              Cancel
            </Button>
          </div>
          {apply.error && <p style={errLine} role="alert">Couldn't apply that. Nothing changed. Try again.</p>}
        </>
      )}

      {msg.status === 'cancelled' && <p className="meta" style={{ margin: 0 }} role="status">Okay, nothing changed.</p>}

      {msg.status === 'applied' && (msg.card || msg.note) && (
        <>
          <p style={{ ...body, display: 'flex', alignItems: 'flex-start', gap: 10 }} role="status">
            <span style={{ color: 'var(--success)', display: 'inline-flex', marginTop: 3 }}>
              <Icon name="check" size={16} />
            </span>
            <span>
              {msg.card ? (
                <>
                  Done. <strong>{msg.card.title}.</strong> {msg.card.effects.join(' · ')}. It's in Notifications › Updates too.
                </>
              ) : (
                <>Done. {msg.note}</>
              )}
            </span>
          </p>
          <div>
            <Button variant="ghost" sm busy={undo.busy} busyLabel="Undoing…" onClick={undo.fire}>
              Undo
            </Button>
          </div>
          {undo.error && <p style={errLine} role="alert">Couldn't undo that. Try again, or use Revert date in Notifications.</p>}
        </>
      )}

      {msg.status === 'undone' && <p className="meta" style={{ margin: 0 }} role="status">{msg.undoSteps ? 'Undone. Your study blocks are back as they were.' : 'Undone. The item and your plan are back as they were.'}</p>}
    </div>
  )
}
