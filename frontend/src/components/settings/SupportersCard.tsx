import { useState } from 'react'
import { Button } from '@/components/ui/Button'
import { Modal } from '@/components/ui/Modal'
import type { SharingResponse, SharingScope, Supporter } from '@/data/contract'
import { useSettingsActions } from '@/data/useSettings'
import { parseLocal, recentLabel, weekdayMonthDay } from '@/lib/format'
import { useAction } from '@/lib/useAction'

/** ["status", "schedule"] -> "status and schedule" */
function scopeWords(scopes: SharingScope[]): string {
  if (scopes.length === 0) return 'nothing yet'
  return scopes.length > 1 ? `${scopes.slice(0, -1).join(', ')} and ${scopes.at(-1)}` : scopes[0]
}

const PRONOUN: Record<string, string> = { Mom: 'She', Dad: 'He' }

/** "People who can see your summary" (DESIGN §6 07): supporter rows with Revoke, then the view log. */
export function SupportersCard({ sharing, today }: { sharing: SharingResponse; today: string }) {
  const [revoking, setRevoking] = useState<Supporter | null>(null)
  return (
    <section aria-labelledby="h-people" className="glass" style={{ padding: '24px 20px 16px', display: 'flex', flexDirection: 'column', gap: 6 }}>
      <h2 id="h-people" className="h2" style={{ padding: '0 8px 6px' }}>People who can see your summary</h2>
      {sharing.supporters.length === 0 && sharing.pendingInvites.length === 0 ? (
        <p className="meta" style={{ margin: 0, padding: '4px 8px 8px' }}>Nobody can see your summary yet. Invite someone above when you want to.</p>
      ) : (
        <ul aria-label="Supporters" style={{ listStyle: 'none', margin: 0, padding: 0 }}>
          {sharing.supporters.map((p) => (
            <li key={p.id} className="row" style={{ display: 'grid', gridTemplateColumns: '44px minmax(0,1fr) auto', gap: 14, alignItems: 'center', padding: '12px 8px' }}>
              <span aria-hidden="true" style={{ width: 44, height: 44, borderRadius: '50%', background: 'var(--hairline-soft)', display: 'inline-flex', alignItems: 'center', justifyContent: 'center', fontWeight: 700, color: 'var(--ink-deep)' }}>
                {p.initials}
              </span>
              <span style={{ display: 'flex', flexDirection: 'column', minWidth: 0 }}>
                <span style={{ fontSize: 16, fontWeight: 600, color: 'var(--ink-deep)', overflowWrap: 'anywhere' }}>{p.name} · {p.relationship}</span>
                <span style={{ fontSize: 14, color: 'var(--steel)' }}>
                  Sees {scopeWords(p.scopes)} · {p.lastViewedAt ? `Last viewed ${recentLabel(p.lastViewedAt, today)}` : 'Has not looked yet'}
                </span>
              </span>
              <Button sm aria-label={`Revoke ${p.name}`} onClick={() => setRevoking(p)}>Revoke</Button>
            </li>
          ))}
          {sharing.pendingInvites.map((p) => (
            <li key={p.id} className="row" style={{ display: 'grid', gridTemplateColumns: '44px minmax(0,1fr)', gap: 14, alignItems: 'center', padding: '12px 8px' }}>
              <span aria-hidden="true" style={{ width: 44, height: 44, borderRadius: '50%', border: '1px dashed var(--stone)', boxSizing: 'border-box' }} />
              <span style={{ display: 'flex', flexDirection: 'column', minWidth: 0 }}>
                <span style={{ fontSize: 16, fontWeight: 600, color: 'var(--ink-deep)', overflowWrap: 'anywhere' }}>{p.email ?? 'Anyone with the code'} · {p.relationship}</span>
                <span style={{ fontSize: 14, color: 'var(--steel)' }}>
                  {p.expiresAt.slice(0, 10) < today
                    ? `Code expired ${weekdayMonthDay(parseLocal(p.expiresAt))} · create a new one above`
                    : `Code made ${recentLabel(p.sentAt, today)} · works until ${weekdayMonthDay(parseLocal(p.expiresAt))} · will see ${scopeWords(p.scopes)} after they join`}
                </span>
              </span>
            </li>
          ))}
        </ul>
      )}
      <div style={{ margin: '8px 8px 0', paddingTop: 12, borderTop: '1px solid rgba(10,19,23,.07)' }}>
        <h3 id="h-log" className="cap" style={{ margin: 0 }}>VIEW LOG</h3>
        {sharing.viewLog.length === 0 ? (
          <p className="meta" style={{ margin: '8px 0 0' }}>No one has viewed your summary.</p>
        ) : (
          <ul aria-labelledby="h-log" style={{ margin: '8px 0 0', padding: 0, listStyle: 'none', display: 'flex', flexDirection: 'column', gap: 8, fontSize: 14, color: 'var(--ink)' }}>
            {sharing.viewLog.map((e) => (
              <li key={`${e.at}-${e.text}`} style={{ overflowWrap: 'anywhere' }}>{e.text} · {recentLabel(e.at, today)}</li>
            ))}
          </ul>
        )}
      </div>
      <RevokeModal who={revoking} onClose={() => setRevoking(null)} />
    </section>
  )
}

function RevokeModal({ who, onClose }: { who: Supporter | null; onClose: () => void }) {
  const { revoke } = useSettingsActions()
  const act = useAction(async () => {
    if (!who) return
    await revoke(who.id)
    onClose()
  })
  const pronoun = who ? (PRONOUN[who.name] ?? 'They') : 'They'
  return (
    <Modal
      open={who !== null}
      onOpenChange={(o) => !o && onClose()}
      title={who ? `Stop sharing with ${who.name}?` : 'Stop sharing?'}
      description={`${pronoun} won't see your summary anymore.`}
    >
      {act.error && <p role="alert" style={{ margin: 0, fontSize: 14, color: 'var(--warn-text)' }}>Couldn't stop sharing. Nothing changed. Try again.</p>}
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        <Button variant="ink" busy={act.busy} busyLabel="Stopping…" onClick={act.fire}>Stop sharing</Button>
        <Button onClick={onClose}>Cancel</Button>
      </div>
    </Modal>
  )
}
