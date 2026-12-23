// Shared stylesheets adopted once into the add-on's shadow root.
// One CSSStyleSheet per component (or one for the shared base), created lazily
// once per module and adopted by every node of that component. Static rules
// live here; node classes are semantic; only runtime-varying values are inline.

const sheets = new Map<string, CSSStyleSheet>()

/** Lazily build one CSSStyleSheet for a named module. */
export function sheetOf(name: string, css: string): CSSStyleSheet {
  let s = sheets.get(name)
  if (!s) {
    s = new CSSStyleSheet()
    s.replaceSync(css)
    sheets.set(name, s)
  }
  return s
}

/** Adopt the shared base plus every component sheet into a shadow root. */
export function adopt(root: ShadowRoot, list: CSSStyleSheet[]): void {
  root.adoptedStyleSheets = list
}

import baseCss from './base.css'
import setupCss from '../setup/setup.css'

/** All stylesheets of this add-on, in cascade order. */
export function allSheets(): CSSStyleSheet[] {
  return [
    sheetOf('base', baseCss),
    sheetOf('setup', setupCss),
  ]
}
