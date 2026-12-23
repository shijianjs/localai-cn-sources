// Semantic custom-element tags for the LocalAI CN Sources page.
//
// The point is a clean, readable DevTools tree: each business region is one
// <ish-*> tag instead of an anonymous <div class="...">. Registration is the
// same defineIfMissing guard used by ktjs-dom-kit: check customElements.get,
// define only once, so repeated module imports are harmless.
//
// These tags are light-DOM semantic containers: the whole page still lives in
// one shadow root (attached by <ish-app>) and adopts its stylesheets there, so
// --dk-* theme tokens inherit in and no host CSS leaks in. Display and layout
// still come from each node's semantic .ish-* class.

export const TAGS = [
  'ish-app',
  'ish-header',
  'ish-setup',
  'ish-status',
  'ish-log',
] as const

export type TagName = (typeof TAGS)[number]

/** Define one tag once; a second call is a no-op (ktjs-dom-kit defineIfMissing). */
export function defineIfMissing(name: TagName): void {
  if (customElements.get(name)) return
  customElements.define(name, class extends HTMLElement {})
}

/** Register every semantic tag of this add-on. Safe to call more than once. */
export function defineTags(): void {
  for (const name of TAGS) defineIfMissing(name)
}

declare global {
  interface HTMLElementTagNameMap {
    'ish-app': HTMLElement
    'ish-header': HTMLElement
    'ish-setup': HTMLElement
    'ish-status': HTMLElement
    'ish-log': HTMLElement
  }
}
