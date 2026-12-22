// The popup: pair with a code, then show the sync status. It talks only to the background worker
// and never sees the device token. Canvas text is never shown here.

import type { PublicState, Reply, Request } from './messages.ts'
import { normalizeCanvasHost, normalizeRunwayBase } from './runway.ts'
import { statusView } from './view.ts'

const DEFAULT_RUNWAY = 'http://localhost:5173'
const DEFAULT_CANVAS = 'canvas.wisc.edu'

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T

const pairView = $('pair-view')
const statusViewEl = $('status-view')
const form = $<HTMLFormElement>('pair-form')
const codeInput = $<HTMLInputElement>('code')
const runwayInput = $<HTMLInputElement>('runway')
const canvasInput = $<HTMLInputElement>('canvas')
const pairButton = $<HTMLButtonElement>('pair-button')
const pairError = $('pair-error')
const badge = $('status-badge')
const statusLine = $('status-line')
const statusMessage = $('status-message')
const checkLine = $('check-line')
const canvasLogin = $<HTMLAnchorElement>('canvas-login')
const syncButton = $<HTMLButtonElement>('sync-button')
const unpairButton = $<HTMLButtonElement>('unpair-button')
const statusError = $('status-error')

function send(request: Request): Promise<Reply> {
  return chrome.runtime.sendMessage(request) as Promise<Reply>
}

function showError(el: HTMLElement, message: string | null): void {
  el.textContent = message ?? ''
  el.hidden = message === null
}

/** The Canvas host of the last state shown (read synchronously by the "Allow access" click). */
let shownCanvasHost: string | null = null
/** True while the primary button reads "Allow access". */
let askingAccess = false

function render(state: PublicState): void {
  shownCanvasHost = state.canvasHost
  pairView.hidden = state.paired
  statusViewEl.hidden = !state.paired
  if (!state.paired) {
    if (!runwayInput.value) runwayInput.value = state.runwayBase ?? DEFAULT_RUNWAY
    if (!canvasInput.value) canvasInput.value = state.canvasHost ?? DEFAULT_CANVAS
    if (state.status.message) showError(pairError, state.status.message)
    return
  }
  const view = statusView(state.status, state.canvasHost ?? '', new Date())
  badge.className = `badge badge--${view.tone}`
  badge.replaceChildren()
  if (view.icon) {
    const img = document.createElement('img')
    img.src = `icons/${view.icon}.svg`
    img.alt = ''
    badge.append(img)
  }
  badge.append(view.badge)
  statusLine.textContent = view.line
  checkLine.textContent = view.checkLine ?? ''
  checkLine.hidden = view.checkLine === null
  statusMessage.textContent = view.message ?? ''
  statusMessage.hidden = view.message === null
  canvasLogin.hidden = !view.showCanvasLogin
  if (state.canvasHost) canvasLogin.href = `https://${state.canvasHost}/login`
  // One primary button per card: "Allow access" takes the place of "Sync now" when needed.
  askingAccess = view.showAllow
  syncButton.disabled = view.syncing
  syncButton.textContent = view.showAllow ? 'Allow access' : view.syncing ? 'Syncing…' : 'Sync now'
}

form.addEventListener('submit', (event) => {
  event.preventDefault()
  showError(pairError, null)
  const runwayBase = normalizeRunwayBase(runwayInput.value)
  const canvasHost = normalizeCanvasHost(canvasInput.value)
  codeInput.setAttribute('aria-invalid', String(codeInput.value.trim() === ''))
  runwayInput.setAttribute('aria-invalid', String(runwayBase === null))
  canvasInput.setAttribute('aria-invalid', String(canvasHost === null))
  if (codeInput.value.trim() === '') return showError(pairError, 'Type the code from the Connect page in Runway.')
  if (runwayBase === null || canvasHost === null) {
    ;(form.querySelector('details') as HTMLDetailsElement).open = true
    return showError(pairError, runwayBase === null
      ? 'Enter the Runway address, for example http://localhost:5173.'
      : 'Enter your Canvas address, for example canvas.wisc.edu.')
  }
  // Ask for exactly the sites this browser will talk to (it must happen on the click). Local
  // Runway addresses are already allowed by the manifest; https sites are optional permissions.
  // Chrome may close this popup while its "Allow" prompt is open, so nothing may wait for the
  // answer: with a local Runway the background worker pairs at once, and the Canvas grant (if it
  // comes) starts the first sync from there (background.ts, permissions.onAdded).
  const code = codeInput.value
  const asked = chrome.permissions.request({ origins: [`https://${canvasHost}/*`, ...(runwayBase.startsWith('https://') ? [`${runwayBase}/*`] : [])] })
  pairButton.disabled = true
  pairButton.textContent = 'Pairing…'
  const pairing = runwayBase.startsWith('https://')
    // A remote Runway can only be called once its permission is granted.
    ? asked.then((granted) => granted
      ? send({ type: 'pair', code, runwayBase, canvasHost })
      : null)
    : send({ type: 'pair', code, runwayBase, canvasHost })
  void pairing.then(async (reply) => {
    pairButton.disabled = false
    pairButton.textContent = 'Pair'
    if (reply === null) return showError(pairError, 'Runway needs to read your Canvas site to pair. Try again and allow it.')
    if (!reply.ok) showError(pairError, reply.message)
    else codeInput.value = ''
    render(reply.state)
  })
})

function askAccess(): void {
  const host = shownCanvasHost
  if (!host) return
  // Called straight from the click (Chrome requires it). The grant itself starts a sync in the
  // background worker, even if this popup has closed by then.
  void chrome.permissions.request({ origins: [`https://${host}/*`] }).then((granted) => {
    if (!granted) showError(statusError, `Runway can't sync until Chrome lets it read ${host}.`)
  })
}

syncButton.addEventListener('click', () => {
  showError(statusError, null)
  if (askingAccess) return askAccess()
  void send({ type: 'sync' }).then((reply) => {
    if (!reply.ok) showError(statusError, reply.message)
    render(reply.state)
  })
})

unpairButton.addEventListener('click', () => {
  if (!window.confirm('Disconnect this browser from Runway? Runway stops getting Canvas updates from it.')) return
  void send({ type: 'unpair' }).then((reply) => render(reply.state))
})

// Live updates while a sync runs (the background worker writes its status to storage).
chrome.storage.onChanged.addListener((changes, area) => {
  if (area === 'local' && ('status' in changes || 'deviceToken' in changes)) {
    void send({ type: 'getState' }).then((reply) => render(reply.state))
  }
})

void send({ type: 'getState' }).then((reply) => render(reply.state))
