import { Button } from '@/components/ui/Button'
import { Drawer } from '@/components/ui/Drawer'
import { useSource } from '@/data/useClass'

/** The source behind a Why line (INTERACTIONS 03), quoted text highlighted. Plain text only. */
export function SourceDocDrawer({ id, onClose }: { id: string | null; onClose: () => void }) {
  const src = useSource(id)
  const doc = src.data
  return (
    <Drawer open={id !== null} onOpenChange={(o) => !o && onClose()} title={doc?.title ?? 'Source'}>
      {src.isLoading ? (
        <div role="status" aria-label="Loading the source" className="skeleton" style={{ height: 96 }} />
      ) : src.isError || !doc ? (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10, alignItems: 'flex-start' }}>
          <p role="alert" style={{ margin: 0, fontSize: 14, color: 'var(--warn-text)' }}>Couldn't load the source. Try again.</p>
          <Button sm onClick={() => void src.refetch()}>Try again</Button>
        </div>
      ) : (
        <>
          <blockquote className="quote" style={{ padding: '16px 18px', margin: 0 }}>
            <Highlighted text={doc.text} part={doc.highlight} />
            <cite>{doc.meta}</cite>
          </blockquote>
          {doc.highlight && <p className="meta" style={{ margin: 0 }}>The highlighted part is what Runway used.</p>}
        </>
      )}
    </Drawer>
  )
}

function Highlighted({ text, part }: { text: string; part: string | null }) {
  const at = part ? text.indexOf(part) : -1
  if (!part || at < 0) return <>“{text}”</>
  return (
    <>
      “{text.slice(0, at)}
      <mark style={{ background: 'rgba(0,100,224,.07)', color: 'var(--ink-deep)', fontWeight: 600, borderRadius: 4, padding: '0 2px' }}>{part}</mark>
      {text.slice(at + part.length)}”
    </>
  )
}
