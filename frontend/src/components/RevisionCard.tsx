import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { Badge } from '@/components/ui/Badge'
import { Button, LinkButton } from '@/components/ui/Button'
import { ApiFailure } from '@/data/api'
import type { RevisionQuestion, RevisionSet } from '@/data/contract'
import { makeRevisionSet } from '@/data/revision'
import { parseLocal, weekdayMonthDay } from '@/lib/format'

/**
 * Class page: practice questions for the class's next exam or quiz, made on request from the class's Canvas files
 * (DESIGN §3.60, INTERACTIONS 03). Every answer shows the excerpt and file it came from.
 */
export function RevisionCard({ classKey, code }: { classKey: string; code: string }) {
  const m = useMutation({ mutationFn: () => makeRevisionSet(classKey) })
  const set = m.data
  const noFiles = m.error instanceof ApiFailure && m.error.code === 'no_materials'
  const error = m.error instanceof ApiFailure ? m.error.message : m.isError ? "Couldn't make a revision set. Try again." : null

  return (
    <section aria-labelledby="h-rev" className="glass" style={{ padding: 24, display: 'flex', flexDirection: 'column', gap: 14 }}>
      <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 16, flexWrap: 'wrap' }}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 4, minWidth: 0 }}>
          <h2 id="h-rev" className="h2">{set ? `Practice for ${set.exam.name}` : 'Revision set'}</h2>
          <p className="meta" style={{ margin: 0 }}>
            {set
              ? `${weekdayMonthDay(parseLocal(set.exam.date))} · ${set.verified} of ${set.requested} questions checked against your ${code} files.`
              : `Practice questions for your next ${code} exam or quiz, made from your course files. Each answer shows where it came from.`}
          </p>
        </div>
        <Button variant="ink" busy={m.isPending} busyLabel="Making questions…" onClick={() => m.mutate()}>
          {set ? 'Make a new set' : 'Make a revision set'}
        </Button>
      </div>
      {m.isPending && <p role="status" className="sr-only">Making questions from your course files.</p>}
      {error && <p role="alert" style={{ margin: 0, fontSize: 14, color: 'var(--warn-text)' }}>{error}</p>}
      {noFiles && (
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          <p className="meta" style={{ margin: 0 }}>To use your slides and notes, let Runway read course files.</p>
          <LinkButton to="/settings/connections" variant="link" sm>Change in Settings</LinkButton>
        </div>
      )}
      {set && <Questions key={m.submittedAt} set={set} />}
    </section>
  )
}

function Questions({ set }: { set: RevisionSet }) {
  return (
    <>
      {set.materialsHeld > 0 && (
        <p className="meta" style={{ margin: 0 }}>
          {set.materialsHeld === 1 ? '1 file was' : `${set.materialsHeld} files were`} left out because it read like instructions to an AI.
        </p>
      )}
      <ol style={{ margin: 0, padding: 0, listStyle: 'none', display: 'flex', flexDirection: 'column', gap: 12 }}>
        {set.questions.map((q, i) => (
          <li key={q.question}>
            <Question q={q} n={i + 1} />
          </li>
        ))}
      </ol>
    </>
  )
}

function Question({ q, n }: { q: RevisionQuestion; n: number }) {
  const [picked, setPicked] = useState<number | null>(null)
  const right = picked === q.correctIndex
  const id = `rev-q${n}`
  return (
    <div className="well" style={{ padding: 16, display: 'flex', flexDirection: 'column', gap: 10 }}>
      <h3 id={id} style={{ margin: 0, fontSize: 16, fontWeight: 600, color: 'var(--ink-deep)' }}>
        {n}. {q.question}
      </h3>
      <div role="group" aria-labelledby={id} style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
        {q.choices.map((c, k) => (
          <Button key={c} aria-pressed={picked === k} disabled={picked !== null && picked !== k} onClick={() => setPicked(k)}>
            {c}
          </Button>
        ))}
      </div>
      {picked !== null && (
        <div role="status" style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          <span style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <Badge tone={right ? 'success' : 'neutral'}>{right ? 'Right' : 'Not quite'}</Badge>
            <span style={{ fontSize: 14, color: 'var(--charcoal)' }}>{q.answer}</span>
          </span>
          <blockquote style={{ margin: 0, fontSize: 14, color: 'var(--charcoal)' }}>
            “{q.source.excerpt}”
            <span style={{ display: 'block', fontSize: 13, color: 'var(--steel)', marginTop: 4 }}>{q.source.name}</span>
          </blockquote>
          {!right && (
            <Button sm variant="link" style={{ alignSelf: 'flex-start' }} onClick={() => setPicked(null)}>
              Try again
            </Button>
          )}
        </div>
      )}
    </div>
  )
}
