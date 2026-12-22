import { useId, useState } from 'react'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Drawer } from '@/components/ui/Drawer'
import { Modal } from '@/components/ui/Modal'
import { QuoteBlock } from '@/components/ui/QuoteBlock'
import type { DecisionCard } from '@/data/contract'
import { useDecisions } from '@/data/useNotifications'
import { useAction } from '@/lib/useAction'
import { parseLocal, weekdayMonthDay } from '@/lib/format'
import { answerLine, BASIC_LINE, dateWords, itemShort, revertedLine, whenLabel } from '@/lib/cards'

const body: React.CSSProperties = { margin: 0, fontSize: 15, color: 'var(--ink)' }
const errLine: React.CSSProperties = { margin: 0, fontSize: 14, color: 'var(--warn-text)' }
const note: React.CSSProperties = { margin: 0, padding: '12px 14px', borderRadius: 14, background: 'rgba(10,19,23,.05)', fontSize: 14, color: 'var(--charcoal)' }

/**
 * Decision card for Notifications > Needs you (DESIGN §3.21): change (applied, undone, reverted)
 * and question (open, answered). Buttons come only from `card.actions`.
 */
export function ChangeCard({ card, today }: { card: DecisionCard; today: string }) {
  const headingId = useId()
  const [source, setSource] = useState(false)
  return (
    <article className="glass" aria-labelledby={headingId} style={{ padding: '26px 28px', display: 'flex', flexDirection: 'column', gap: 14, minWidth: 0 }}>
      <div style={{ display: 'flex', alignItems: 'baseline', gap: 12, flexWrap: 'wrap' }}>
        {/* Red only while the card still needs the student (QA1 L7): gone once answered, undone or reverted. */}
        {(card.state === 'open' || card.state === 'applied') && (
          <span className="dot" aria-hidden="true" style={{ width: 10, height: 10, alignSelf: 'center', background: 'var(--warn)' }} />
        )}
        <h2 id={headingId} className="h2" style={{ flex: 1, minWidth: 0, overflowWrap: 'anywhere' }}>
          {card.title}
        </h2>
        <span className="meta">{whenLabel(card.createdAt, today)}</span>
      </div>
      {card.explanation.state === 'basic' && (
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
          <Badge tone="neutral">Basic update</Badge>
          <span className="meta">{BASIC_LINE}</span>
        </div>
      )}
      {card.quote && (
        <QuoteBlock source={card.quote.sourceLabel}>
          <span style={{ overflowWrap: 'anywhere' }}>{card.quote.text}</span>
        </QuoteBlock>
      )}
      {card.kind === 'question' ? <QuestionBody card={card} onSource={() => setSource(true)} /> : <ChangeBody card={card} onSource={() => setSource(true)} />}
      <SourceDrawer card={card} open={source} onOpenChange={setSource} />
    </article>
  )
}

function ChangeBody({ card, onSource }: { card: DecisionCard; onSource: () => void }) {
  const { decide } = useDecisions()
  const [confirm, setConfirm] = useState(false)
  const undo = useAction(() => decide(card.id, 'undo'))
  const redo = useAction(() => decide(card.id, 'redo'))
  const revert = useAction(async () => {
    await decide(card.id, 'revert-date')
    setConfirm(false)
  })
  const d = dateWords(card)
  const item = card.date ? itemShort(card.date.item) : 'The date'
  const struck = card.state !== 'applied'
  const busy = undo.busy || redo.busy || revert.busy
  const failed = undo.error ? 'undo' : redo.error ? 'redo' : revert.error && !confirm ? 'revert' : null
  const retry = failed === 'undo' ? undo.fire : failed === 'redo' ? redo.fire : () => setConfirm(true)

  return (
    <>
      {card.changed && (
        <p style={body}>
          <strong>What I changed:</strong>{' '}
          <span style={struck ? { color: 'var(--stone)', textDecoration: 'line-through' } : undefined}>{card.changed}</span>
        </p>
      )}
      {card.state === 'undone' && (
        <p style={note} role="status">
          Plan undone. {item} stays on {d.to}, but your prep may not cover the last days before it.
        </p>
      )}
      {card.state === 'reverted' && (
        <p style={note} role="status">
          {revertedLine(item, d.from)}
        </p>
      )}
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        {card.actions.includes('undo_plan') && (
          <Button variant="ghost" busy={undo.busy} busyLabel="Undoing…" disabled={busy} onClick={undo.fire}>Undo plan</Button>
        )}
        {card.actions.includes('redo_plan') && (
          <Button variant="ghost" busy={redo.busy} busyLabel="Redoing…" disabled={busy} onClick={redo.fire}>Redo plan</Button>
        )}
        {card.actions.includes('revert_date') && (
          <Button variant="ghost" disabled={busy} onClick={() => setConfirm(true)}>Undo date too…</Button>
        )}
        {card.actions.includes('redo_all') && (
          <Button variant="ghost" busy={redo.busy} busyLabel="Redoing…" disabled={busy} onClick={redo.fire}>Redo (use {d.toShort} again)</Button>
        )}
        {card.actions.includes('see_source') && card.quote && (
          <Button variant="link" onClick={onSource}>See full announcement</Button>
        )}
      </div>
      {failed && (
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
          <p style={errLine} role="alert">
            {failed === 'undo' ? "Couldn't undo the plan." : failed === 'redo' ? "Couldn't redo the plan." : "Couldn't revert the date."} Your plan didn't change. Try again.
          </p>
          <Button variant="ghost" sm onClick={retry}>Try again</Button>
        </div>
      )}
      {card.actions.includes('revert_date') && (
        <Modal open={confirm} onOpenChange={setConfirm} title="Keep the old date?" description={`${item} would go back to ${d.from}, and your plan with it.`}>
          {card.quote && <QuoteBlock source={card.quote.sourceLabel}>{card.quote.text}</QuoteBlock>}
          <p style={body}>
            Old date: <strong>{d.from}</strong> · New date: <strong>{d.to}</strong>
          </p>
          {revert.error && (
            <p style={errLine} role="alert">Couldn't revert the date. Your plan didn't change. Try again.</p>
          )}
          <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
            <Button variant="ink" busy={revert.busy} busyLabel="Reverting…" onClick={revert.fire}>Yes, keep {d.fromShort}</Button>
            <Button variant="ghost" disabled={revert.busy} onClick={() => setConfirm(false)}>Keep {d.toShort}</Button>
          </div>
        </Modal>
      )}
    </>
  )
}

function QuestionBody({ card, onSource }: { card: DecisionCard; onSource: () => void }) {
  const { decide, reopen } = useDecisions()
  const yes = useAction(() => decide(card.id, 'answer-yes'))
  const no = useAction(() => decide(card.id, 'answer-no'))
  const change = useAction(() => reopen(card.id), 0)
  const d = dateWords(card)
  const item = card.date ? itemShort(card.date.item) : 'this'
  const pct = Math.round((card.certainty ?? 0) * 100)
  const busy = yes.busy || no.busy

  if (card.state === 'answered') {
    return (
      <>
        <p style={body} role="status">{answerLine(card)}</p>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          {card.actions.includes('change_answer') && (
            <Button variant="link" disabled={change.busy} onClick={change.fire}>Change answer</Button>
          )}
          {card.actions.includes('see_source') && card.quote && <Button variant="link" onClick={onSource}>See full announcement</Button>}
        </div>
      </>
    )
  }
  return (
    <>
      <p style={body}>
        {card.date ? (
          <>I'm {pct}% sure this moves {item}. <strong>Nothing has changed yet.</strong> Your plan still prepares for {d.from}.</>
        ) : (
          <>The announcement isn't clear, and I'm only {pct}% sure something changed. <strong>Nothing has changed yet.</strong> Your plan stays as it is.</>
        )}
      </p>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        {card.actions.includes('answer_yes') && (
          <Button variant="ink" busy={yes.busy} busyLabel="Saving…" disabled={busy} onClick={yes.fire}>Yes, it moved</Button>
        )}
        {card.actions.includes('answer_no') && (
          <Button variant="ghost" busy={no.busy} busyLabel="Saving…" disabled={busy} onClick={no.fire}>No</Button>
        )}
      </div>
      {(yes.error || no.error) && (
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
          <p style={errLine} role="alert">Couldn't save your answer. Your plan didn't change. Try again.</p>
          <Button variant="ghost" sm onClick={yes.error ? yes.fire : no.fire}>Try again</Button>
        </div>
      )}
    </>
  )
}

/** The source behind a card, in a side drawer. Text is rendered as text, never as HTML. */
export function SourceDrawer({ card, open, onOpenChange }: { card: DecisionCard; open: boolean; onOpenChange: (o: boolean) => void }) {
  return (
    <Drawer open={open} onOpenChange={onOpenChange} title={card.title}>
      {card.quote ? (
        <QuoteBlock source={card.quote.sourceLabel}>
          <span style={{ overflowWrap: 'anywhere' }}>{card.quote.text}</span>
        </QuoteBlock>
      ) : (
        <p style={body}>{card.explanation.text ?? BASIC_LINE}</p>
      )}
      {card.date && (
        <p className="meta" style={{ margin: 0 }}>
          {card.date.item}: {weekdayMonthDay(parseLocal(card.date.from))} → {weekdayMonthDay(parseLocal(card.date.to))}
        </p>
      )}
    </Drawer>
  )
}
