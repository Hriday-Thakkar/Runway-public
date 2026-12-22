import { useState } from 'react'
import { Badge } from '@/components/ui/Badge'
import { Button, LinkButton } from '@/components/ui/Button'
import { Modal } from '@/components/ui/Modal'
import { SourceDrawer } from '@/components/ChangeCard'
import type { DecisionCard } from '@/data/contract'
import { useDecisions } from '@/data/useNotifications'
import { useAction } from '@/lib/useAction'
import { answerLine, BASIC_LINE, dateWords, itemShort, whenLabel } from '@/lib/cards'
import { LOCAL_ONLY } from '@/data/mode'

/** Notifications > Updates: one glass card of rows (DESIGN §6 "05 Notifications", §3.23 updates row). */
export function UpdatesList({ cards, today }: { cards: DecisionCard[]; today: string }) {
  return (
    <section aria-label="Updates" className="glass" style={{ padding: '8px 12px', display: 'flex', flexDirection: 'column' }}>
      {cards.map((c, i) => (
        <UpdateRow key={c.id} card={c} today={today} first={i === 0} />
      ))}
    </section>
  )
}

/** A change card that cancelled an item (title "Final Exam cancelled", effect "Exam: cancelled (was …)"). */
const isCancel = (card: DecisionCard) => / cancelled$/.test(card.title) || card.effects.some((e) => /: cancelled\b/.test(e))

function rowText(card: DecisionCard): string {
  if (card.explanation.state === 'basic') return BASIC_LINE
  if (card.kind === 'question') return card.state === 'answered' ? answerLine(card) : 'Waiting for your answer.'
  if (card.kind === 'change') {
    if (card.state === 'undone') return `Plan undone. ${card.changed ?? ''}`.trim()
    if (card.state === 'reverted' && isCancel(card)) return "Brought back. It's due again and in your plan."
    if (card.state === 'reverted') return LOCAL_ONLY ? 'You kept the old date.' : 'Date and plan reverted.'
    return card.changed ?? ''
  }
  return card.explanation.text ?? ''
}

function UpdateRow({ card, today, first }: { card: DecisionCard; today: string; first: boolean }) {
  const { decide } = useDecisions()
  const [source, setSource] = useState(false)
  const undo = useAction(() => decide(card.id, 'undo'))
  const redo = useAction(() => decide(card.id, 'redo'))
  const [confirm, setConfirm] = useState(false)
  const revert = useAction(async () => {
    await decide(card.id, 'revert-date')
    setConfirm(false)
  })
  const failed = undo.error || redo.error
  const cancel = isCancel(card)
  const item = card.date ? itemShort(card.date.item) : cancel ? card.title.replace(/ cancelled$/, '') : 'The item'
  const d = dateWords(card)
  return (
    <div
      className="row"
      style={{ display: 'flex', alignItems: 'center', gap: 16, padding: '16px 14px', borderTop: first ? undefined : '1px solid rgba(10,19,23,.08)', borderRadius: first ? undefined : 0, flexWrap: 'wrap' }}
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: 4, flex: 1, minWidth: 220 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
          <h3 style={{ margin: 0, fontSize: 17, fontWeight: 600, color: 'var(--ink-deep)', overflowWrap: 'anywhere' }}>{card.title}</h3>
          {card.kind === 'held' && <Badge tone="neutral">Held for review</Badge>}
          {card.explanation.state === 'basic' && <Badge tone="neutral">Basic update</Badge>}
        </div>
        <p style={{ margin: 0, fontSize: 15, color: 'var(--charcoal)', overflowWrap: 'anywhere' }}>{rowText(card)}</p>
        {failed && (
          <p role="alert" style={{ margin: 0, fontSize: 14, color: 'var(--warn-text)' }}>
            Couldn't {undo.error ? 'undo' : 'redo'} the plan. Your plan didn't change. Try again.
          </p>
        )}
      </div>
      <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
        {card.actions.includes('read_source') && <Button sm onClick={() => setSource(true)}>Read it</Button>}
        {card.actions.includes('see_source') && card.quote && <Button sm onClick={() => setSource(true)}>See announcement</Button>}
        {card.actions.includes('open_plan') && <LinkButton sm to="/plan">Open plan</LinkButton>}
        {card.actions.includes('undo_plan') && (
          <Button sm busy={undo.busy} busyLabel="Undoing…" onClick={undo.fire}>{failed ? 'Try again' : 'Undo'}</Button>
        )}
        {(card.actions.includes('redo_plan') || card.actions.includes('redo_all')) && (
          <Button sm busy={redo.busy} busyLabel="Redoing…" onClick={redo.fire}>{failed ? 'Try again' : 'Redo'}</Button>
        )}
        {card.actions.includes('revert_date') && (
          <Button sm disabled={undo.busy || redo.busy} onClick={() => setConfirm(true)}>{cancel ? 'Bring it back…' : 'Undo date too…'}</Button>
        )}
      </div>
      <span className="meta" style={{ minWidth: 104, textAlign: 'right' }}>{whenLabel(card.createdAt, today)}</span>
      <SourceDrawer card={card} open={source} onOpenChange={setSource} />
      {card.actions.includes('revert_date') && (
        <Modal
          open={confirm}
          onOpenChange={setConfirm}
          title={cancel ? `Bring back ${item}?` : 'Keep the old date?'}
          description={cancel ? `${item} would be due again${d.from ? ` on ${d.from}` : ''}, and your plan would make room for it.` : `${item} would go back to ${d.from}, and your plan with it.`}
        >
          {revert.error && (
            <p role="alert" style={{ margin: 0, fontSize: 14, color: 'var(--warn-text)' }}>
              Couldn't {cancel ? 'bring it back' : 'revert the date'}. Your plan didn't change. Try again.
            </p>
          )}
          <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
            <Button variant="ink" busy={revert.busy} busyLabel={cancel ? 'Bringing it back…' : 'Reverting…'} onClick={revert.fire}>
              {cancel ? 'Yes, bring it back' : `Yes, keep ${d.fromShort}`}
            </Button>
            <Button variant="ghost" disabled={revert.busy} onClick={() => setConfirm(false)}>{cancel ? 'Keep it cancelled' : `Keep ${d.toShort}`}</Button>
          </div>
        </Modal>
      )}
    </div>
  )
}
