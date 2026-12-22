// Copies the manifest, popup page and the design icons it uses into dist/ (the folder Chrome loads).
import { copyFileSync, mkdirSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
const dist = join(root, 'dist')
mkdirSync(join(dist, 'icons'), { recursive: true })
for (const file of ['manifest.json', 'popup.html', 'popup.css']) {
  copyFileSync(join(root, 'static', file), join(dist, file))
}
for (const icon of ['logo.svg', 'check.svg', 'sync.svg']) {
  copyFileSync(join(root, '..', 'design', 'icons', icon), join(dist, 'icons', icon))
}
