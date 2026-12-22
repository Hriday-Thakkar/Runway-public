import { useId, useState } from 'react'
import { Button } from '@/components/ui/Button'
import { useSendNote } from '@/data/useSupporter'

const MAX = 500

/** "Leave {name} a note" (DESIGN §6 08b): textarea + one ink "Send note". The note lands in the student's Updates. */
export function NoteForm({ studentId, firstName, onSent }: { studentId: string; firstName: string; onSent: (msg: string) => void }) {
  const id = useId()
  const [text, setText] = useState('')
  const [error, setError] = useState<string | null>(null)
  const send = useSendNote(studentId)
  const submit = () => {
    const t = text.trim()
    if (!t) return setError(`Write a note for ${firstName} first.`)
    setError(null)
    send.mutate(t, {
      onSuccess: () => {
        setText('')
        onSent(`Note sent. ${firstName} will see it in Updates.`)
      },
    })
  }
  const errId = `${id}-err`
  const failed = send.isError && !error
  return (
    <form
      noValidate
      onSubmit={(e) => {
        e.preventDefault()
        submit()
      }}
      style={{ display: 'flex', flexDirection: 'column', gap: 6, borderTop: '1px solid var(--divider)', paddingTop: 14 }}
    >
      <label htmlFor={id} style={{ fontSize: 15, fontWeight: 600, color: 'var(--ink-deep)' }}>Leave {firstName} a note</label>
      <textarea
        id={id}
        rows={3}
        maxLength={MAX}
        className="textarea"
        placeholder="Good luck on Friday!"
        value={text}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? errId : undefined}
        onChange={(e) => {
          setText(e.target.value)
          if (error) setError(null)
        }}
      />
      {error && <span id={errId} style={{ fontSize: 14, color: 'var(--warn-text)' }}>{error}</span>}
      {failed && <span role="alert" style={{ fontSize: 14, color: 'var(--warn-text)' }}>Couldn't send your note. Try again.</span>}
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginTop: 4 }}>
        <Button type="submit" variant="ink" busy={send.isPending} busyLabel="Sending…">Send note</Button>
        {text.length > MAX - 100 && <span className="meta">{MAX - text.length} characters left</span>}
      </div>
    </form>
  )
}
