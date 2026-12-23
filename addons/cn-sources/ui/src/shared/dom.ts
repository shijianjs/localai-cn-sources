// Small native-DOM helpers shared by the retained-mode components.
// Nodes are created once and held in component fields; state changes only
// touch the relevant node through named setters. No innerHTML, no re-render.

export type Attrs = Record<string, unknown>
export type Child = Node | string | number | null | undefined | false

const EVENT = /^on[A-Z]/

/** Create one element, set attributes/properties/listeners, append children. */
export function el<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  attrs?: Attrs,
  ...children: Child[]
): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag)
  if (attrs) applyAttrs(node, attrs)
  append(node, children)
  return node
}

/** Create one element in the SVG namespace (used by custom visuals only). */
export function svgEl<K extends keyof SVGElementTagNameMap>(
  tag: K,
  attrs?: Attrs,
): SVGElementTagNameMap[K] {
  const node = document.createElementNS('http://www.w3.org/2000/svg', tag)
  if (attrs) applyAttrs(node, attrs)
  return node
}

/** Official <iconify-icon> web component; size is set via font-size only. */
export function icon(name: string, size?: string): HTMLElement {
  const node = document.createElement('iconify-icon')
  node.setAttribute('icon', name)
  node.setAttribute('aria-hidden', 'true')
  if (size) node.style.fontSize = size
  return node
}

/** Hoverable info hint using an iconify icon; the detailed text lives in the bubble. */
export function infoTip(text: string): HTMLElement {
  const ico = icon('lucide:info')
  ico.classList.add('ish-tip__icon')
  const bubble = el('span', { class: 'ish-tip__bubble', role: 'tooltip' }, text)
  return el('span', { class: 'ish-tip', tabIndex: 0, 'aria-label': text }, ico, bubble)
}

/** Compact icon-only button; the label lives in the native tooltip + aria-label. */
export function iconButton(title: string, ico: string, onClick: () => void,
  variant = ''): HTMLButtonElement {
  const cls = ['ish-btn', 'ish-btn--icon', variant && `ish-btn--${variant}`]
    .filter(Boolean).join(' ')
  return el('button', { type: 'button', class: cls, title, 'aria-label': title, onClick },
    icon(ico))
}

/** Append a child list, skipping null/undefined/false. */
export function append(parent: Node, children: Child[]): void {
  for (const child of children) {
    if (child === null || child === undefined || child === false) continue
    parent.appendChild(typeof child === 'string' || typeof child === 'number'
      ? document.createTextNode(String(child))
      : child)
  }
}

/** Replace only the text content of a node (no subtree rebuild). */
export function setText(node: Node, value: string | number | null | undefined): void {
  const text = value === null || value === undefined ? '' : String(value)
  if (node.textContent !== text) node.textContent = text
}

/** Toggle a semantic class without touching anything else. */
export function setClass(node: Element, name: string, on: boolean): void {
  node.classList.toggle(name, on)
}

function applyAttrs(node: Element, attrs: Attrs): void {
  for (const [key, value] of Object.entries(attrs)) {
    if (value === null || value === undefined || value === false) continue
    if (EVENT.test(key)) {
      const type = key.slice(2).toLowerCase()
      if (typeof value === 'function') node.addEventListener(type, value as EventListener)
      continue
    }
    if (key === 'class') {
      node.setAttribute('class', String(value))
      continue
    }
    if (key === 'text') {
      node.textContent = String(value)
      continue
    }
    if (key === 'value' || key === 'disabled' || key === 'checked') {
      ;(node as unknown as Record<string, unknown>)[key] = value
      continue
    }
    node.setAttribute(key, value === true ? '' : String(value))
  }
}
