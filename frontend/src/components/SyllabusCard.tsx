import { useEffect, useRef, useState } from 'react'
import { Button } from '@/components/ui/Button'
import type { ClassDetail, ClassSyllabus } from '@/data/contract'
import { LOCAL_ONLY } from '@/data/mode'
import { useSetSyllabus } from '@/data/useClass'
import { dueLabel } from '@/lib/format'
import { topicLabel } from '@/lib/standing'

const MAX_CHARS = 60_000 // the same limit the server holds
const REFRESH_AFTER_MS = [3000, 8000, 20000] // the read runs after the answer; look again a few times

const NONE: ClassSyllabus = {
  status: 'none',
  scale: { source: 'default', cutoffs: [] },
  standing: null,
  groups: [],
  assessments: [],
  policies: [],
  conflicts: [],
  sources: [],
  readAt: null,
}

/**
 * "From your syllabus" (DESIGN 3.57): the class's own letter boundaries, weights, dates and policies as
 * Runway read them, with the student's own words as the evidence. A class whose syllabus Runway cannot
 * read gets a paste box, so no class is left without context.
 */
export function SyllabusCard({ detail }: { detail: ClassDetail }) {
  const { key, code } = detail.class
  const s = detail.syllabus ?? NONE
  const [adding, setAdding] = useState(false)
  const [text, setText] = useState('')
  const [status, setStatus] = useState<'idle' | 'sending' | 'sent' | 'saved' | 'error'>('idle')
  const set = useSetSyllabus(key)
  const timers = useRef<number[]>([])
  useEffect(() => () => timers.current.forEach((t) => window.clearTimeout(t)), [])

  async function send() {
    setStatus('sending')
    try {
      const result = await set.send(text)
      setStatus(result.status === 'saved' ? 'saved' : 'sent')
      setAdding(false)
      setText('')
      if (!LOCAL_ONLY) timers.current = REFRESH_AFTER_MS.map((ms) => window.setTimeout(() => void set.refresh(), ms))
    } catch {
      setStatus('error')
    }
  }

  const form = (
    <form
      onSubmit={(e) => {
        e.preventDefault()
        if (text.trim()) void send()
      }}
      style={{ display: 'flex', flexDirection: 'column', gap: 10 }}
    >
      <label htmlFor={`syl-${key}`} style={{ fontSize: 14, fontWeight: 700, color: 'var(--ink-deep)' }}>
        Paste your {code} syllabus
      </label>
      <textarea
        id={`syl-${key}`}
        className="input"
        value={text}
        maxLength={MAX_CHARS}
        onChange={(e) => {
          setText(e.target.value)
          if (status === 'error') setStatus('idle')
        }}
        aria-describedby={`syl-hint-${key}`}
        style={{ height: 'auto', minHeight: 160, borderRadius: 12, padding: '10px 12px', resize: 'vertical' }}
      />
      <span id={`syl-hint-${key}`} style={{ fontSize: 13, color: 'var(--steel)' }}>
        Runway reads it the same way as one from Canvas. It never changes your grades or due dates.
      </span>
      <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
        <Button type="submit" variant="ink" busy={status === 'sending'} busyLabel="Sending…" disabled={!text.trim()}>
          Read my syllabus
        </Button>
        {adding && <Button onClick={() => setAdding(false)}>Cancel</Button>}
      </div>
    </form>
  )

  const note =
    status === 'sent'
      ? LOCAL_ONLY
        ? "Saved. This demo doesn't read syllabi yet."
        : 'Saved. Runway is reading it; this page updates in a moment.'
      : status === 'saved'
        ? 'Saved. Runway will read it at your next sync.'
        : status === 'error'
          ? "Couldn't save your syllabus. Nothing changed. Try again."
          : ''

  return (
    <section aria-labelledby="h-syl" className="glass" style={{ padding: 28, display: 'flex', flexDirection: 'column', gap: 16 }}>
      <h2 id="h-syl" className="h2">From your syllabus</h2>
      {s.status === 'ok' ? <Read detail={detail} s={s} /> : <Unread code={code} status={s.status} files={s.files ?? []} />}
      {s.status !== 'ok' || adding ? (
        form
      ) : (
        <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
          {s.sources.length > 0 && <span className="meta">Read from {s.sources.join(', ')}.</span>}
          <Button sm onClick={() => setAdding(true)}>Paste a different syllabus</Button>
        </div>
      )}
      <p role="status" style={{ margin: 0, fontSize: 14, color: status === 'error' ? 'var(--warn-text)' : 'var(--steel)' }}>{note}</p>
    </section>
  )
}

function Unread({ code, status, files }: { code: string; status: ClassSyllabus['status']; files: NonNullable<ClassSyllabus['files']> }) {
  const line =
    status === 'held'
      ? 'Runway held this syllabus. Part of it was written to instruct an assistant, so Runway ignored it and used nothing from it. Nothing changed.'
      : status === 'empty'
        ? `Runway read the ${code} syllabus but found no grading details it could check. Paste the text to try again.`
        : `Runway hasn't found a ${code} syllabus yet. It looks on the Syllabus tab, the front page, Pages, Files and modules, and opens a PDF or Word syllabus when Canvas lets it. If it can't, paste the text here.`
  const unread = files.filter((f) => f.status !== 'ok')
  return (
    <>
      <p style={{ margin: 0, fontSize: 15, color: 'var(--charcoal)' }}>{line}</p>
      {unread.length > 0 && (
        <p style={{ margin: 0, fontSize: 14, color: 'var(--charcoal)' }}>
          Runway found {unread.map((f) => `“${f.name}”`).join(' and ')} but could not read text in {unread.length === 1 ? 'it' : 'them'} (a scan, a locked file or a type it does not open). Paste the text here instead.
        </p>
      )}
    </>
  )
}

function Read({ detail, s }: { detail: ClassDetail; s: ClassSyllabus }) {
  const here = s.standing?.letter ?? null
  const dated = s.assessments.filter((a) => a.date && a.name)
  const weights = s.groups.filter((g) => g.name && g.weightPct !== null)
  return (
    <>
      <div className="stack-sm" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 16 }}>
        {s.scale.cutoffs.length > 0 && (
          <div className="well" style={{ padding: '14px 16px', display: 'flex', flexDirection: 'column', gap: 6 }}>
            <span className="cap" style={{ margin: 0 }}>{detail.class.code} grade boundaries</span>
            <ul style={{ margin: 0, padding: 0, listStyle: 'none', display: 'flex', flexDirection: 'column', gap: 2 }}>
              {s.scale.cutoffs.map((c) => (
                <li key={c.letter} style={{ display: 'flex', justifyContent: 'space-between', gap: 8, fontSize: 15, fontWeight: c.letter === here ? 700 : 400, color: 'var(--ink-deep)' }}>
                  <span>{c.letter}{c.letter === here ? ' · you are here' : ''}</span>
                  <span className="num">{c.minPct}% and up</span>
                </li>
              ))}
            </ul>
            <span className="meta">
              {s.scale.source === 'syllabus' ? 'Your syllabus gave this scale.' : "Your syllabus didn't give a scale, so Runway uses the standard one."}
            </span>
          </div>
        )}
        {weights.length > 0 && (
          <div className="well" style={{ padding: '14px 16px', display: 'flex', flexDirection: 'column', gap: 6 }}>
            <span className="cap" style={{ margin: 0 }}>How it is graded</span>
            <ul style={{ margin: 0, padding: 0, listStyle: 'none', display: 'flex', flexDirection: 'column', gap: 2 }}>
              {weights.map((g) => (
                <li key={g.name} style={{ display: 'flex', justifyContent: 'space-between', gap: 8, fontSize: 15, color: 'var(--ink-deep)' }}>
                  <span>{g.name}</span>
                  <span className="num">{g.weightPct}%</span>
                </li>
              ))}
            </ul>
          </div>
        )}
        {dated.length > 0 && (
          <div className="well" style={{ padding: '14px 16px', display: 'flex', flexDirection: 'column', gap: 6 }}>
            <span className="cap" style={{ margin: 0 }}>Dates in the syllabus</span>
            <ul style={{ margin: 0, padding: 0, listStyle: 'none', display: 'flex', flexDirection: 'column', gap: 2 }}>
              {dated.map((a) => (
                <li key={`${a.name}-${a.date}`} style={{ display: 'flex', justifyContent: 'space-between', gap: 8, fontSize: 15, color: 'var(--ink-deep)' }}>
                  <span>{a.name}</span>
                  <span className="num">{dueLabel(a.date as string)}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
      {s.conflicts.length > 0 && (
        <p style={{ margin: 0, fontSize: 14, color: 'var(--charcoal)' }}>
          {s.conflicts.map((c) => `For ${c.name}, the syllabus says ${dueLabel(c.syllabusDate)} and Canvas says ${dueLabel(c.canvasDate)}.`).join(' ')}{' '}
          Runway keeps Canvas's date.
        </p>
      )}
      {s.policies.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          <span className="cap" style={{ margin: 0 }}>Policies</span>
          {s.policies.map((p) => (
            <blockquote key={`${p.topic}-${p.quote}`} style={{ margin: 0, fontSize: 14, color: 'var(--charcoal)' }}>
              <strong style={{ color: 'var(--ink-deep)' }}>{topicLabel(p.topic)}.</strong> “{p.quote}”
            </blockquote>
          ))}
        </div>
      )}
    </>
  )
}
