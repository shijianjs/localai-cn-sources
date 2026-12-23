import { build } from 'esbuild'
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = dirname(fileURLToPath(import.meta.url))
const src = join(root, 'src')
const out = join(root, 'dist')

// The native-DOM UI is a retained-mode component tree inside one shadow root.
// Styles are authored as per-component .css files but bundled as text and
// adopted via CSSStyleSheet at runtime, so they never rely on the host's
// scoped <style> injection and stay isolated from the host's CSS.
await build({
  entryPoints: [join(src, 'index.ts')],
  outfile: join(out, 'ui', 'cn-sources.js'),
  bundle: true,
  format: 'esm',
  platform: 'browser',
  target: ['es2020'],
  loader: { '.css': 'text' },
  minify: false,
  sourcemap: false,
  logLevel: 'info',
})

// The host supplies React through the SDK only for the thin mount bridge. A
// bundle that imports React, or calls require(), would either fail to load or
// break hooks with a second copy.
const js = readFileSync(join(out, 'ui', 'cn-sources.js'), 'utf8')
const bad = /\bfrom\s*['"]react(?:-dom)?(?:\/[^'"]*)?['"]/.exec(js)
if (bad) throw new Error(`the bundle must not import React: found ${bad[0]}`)
if (/\brequire\(/.test(js)) throw new Error('the bundle must not call require()')
console.log(`built ${out}`)
