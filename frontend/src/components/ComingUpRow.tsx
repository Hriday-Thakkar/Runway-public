import { Link } from 'react-router-dom'
import { StatusBadge } from '@/components/ui/Badge'
import { clock, dayShort, parseLocal, weekdayMonthDay } from '@/lib/format'
import type { ComingUpItem } from '@/data/contract'

export function DateTile({ date, warn }: { date: Date; warn?: boolean }) {
  return (
    <span
      style={{
        width: 52, height: 52, borderRadius: 14, background: 'rgba(255,255,255,.8)', border: '1px solid rgba(10,19,23,.06)',
        display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', lineHeight: 1.1,
      }}
    >
      <span style={{ fontSize: 11, fontWeight: 700, color: warn ? 'var(--warn)' : 'var(--steel)', textTransform: 'uppercase' }}>{dayShort(date)}</span>
      <span className="num" style={{ fontSize: 20, fontWeight: 600, color: 'var(--ink-deep)' }}>{date.getDate()}</span>
    </span>
  )
}

/** A due-date row. `code` is the class code ("ECON 101"); it is dropped from the title ("Quiz 8"). */
export function ComingUpRow({ a, code, thisWeek }: { a: ComingUpItem; code: string; thisWeek: (d: Date) => boolean }) {
  const due = parseLocal(a.dueAt)
  const title = a.title.startsWith(`${code} `) ? a.title.slice(code.length + 1) : a.title
  const moved = a.movedFrom ? weekdayMonthDay(parseLocal(a.movedFrom)) : null
  return (
    <Link
      to={`/classes/${a.classKey.toLowerCase()}`}
      className="row"
      style={{ display: 'grid', gridTemplateColumns: '52px minmax(0,1fr) auto', gap: 14, alignItems: 'center', padding: '10px 8px', color: 'var(--ink)' }}
    >
      <DateTile date={due} warn={thisWeek(due)} />
      <span style={{ display: 'flex', flexDirection: 'column', lineHeight: 1.35, minWidth: 0 }}>
        <span style={{ fontSize: 16, fontWeight: 600, color: 'var(--ink-deep)' }}>{title}</span>
        <span style={{ fontSize: 14, color: 'var(--steel)' }}>
          {code} · {clock(due)}
          {moved ? ` · was ${moved}` : ''}
        </span>
      </span>
      {a.status ? <StatusBadge status={a.status} /> : null}
    </Link>
  )
}
