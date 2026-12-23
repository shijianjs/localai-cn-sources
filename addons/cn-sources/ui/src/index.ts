// Entry point: the thin React mount bridge plus the App controller.
//
// LocalAI loads this ES module and calls createAddon(sdk). The returned
// Component is a plain React function component that only creates one host
// <div> and mounts a retained-mode native-DOM App into its shadow root.
// Everything below the bridge is plain TypeScript + DOM; the host's React and
// component kit are not used by the page itself.

import 'iconify-icon'
import { el } from './shared/dom'
import { defineTags } from './shared/tags'
import { adopt, allSheets } from './shared/sheet'
import { SetupView } from './setup/setup'
import { loadMeta } from './domain/meta'
import {
  ApiError, applyCn, listMarketplaces, listSources, restoreOfficial,
  setMarketplaceEnabled, setSourceEnabled,
} from './domain/apply'
import type { Meta, MetaResult } from './domain/meta'
import type { HostApi } from './domain/apply'
import type { AddonSdk, Addon } from '../sdk'

/** The whole page: owns metadata and wires the Setup view to the host API. */
class App {
  private readonly sdk: AddonSdk
  private readonly shadow: ShadowRoot
  private readonly setupView: SetupView
  private meta: Meta | null = null
  private metaResult: MetaResult | null = null
  private readonly api: HostApi

  constructor(sdk: AddonSdk, host: HTMLElement) {
    this.sdk = sdk
    this.shadow = host.attachShadow({ mode: 'open' })
    adopt(this.shadow, allSheets())
    this.api = { call: (method, path, body) => this.call(method, path, body) }

    this.setupView = new SetupView({
      loadMeta: () => this.ensureMeta(),
      listSources: () => listSources(this.api),
      listMarketplaces: () => listMarketplaces(this.api),
      apply: (opts) => applyCn(this.api, this.requireMeta(), opts),
      restore: () => restoreOfficial(this.api, this.requireMeta()),
      setSourceEnabled: (id, enabled) => setSourceEnabled(this.api, id, enabled),
      setMarketplaceEnabled: (id, enabled) => setMarketplaceEnabled(this.api, id, enabled),
    })

    const root = el('ish-app', { class: 'ish-page' },
      el('ish-header', { class: 'ish-header' },
        el('div', { class: 'ish-header__bar' },
          el('h1', { class: 'ish-header__title' }, 'LocalAI 国内源')),
        el('p', { class: 'ish-header__supporting' },
          '把 LocalAI 的模型库、后端库、附加组件与插件 marketplace 切换到中国大陆可下载的镜像索引。')),
      this.setupView.root)
    this.shadow.append(root)
  }

  mount(): void {
    void this.setupView.init()
  }

  dispose(): void {
    this.shadow.replaceChildren()
  }

  private async ensureMeta(): Promise<MetaResult> {
    if (!this.metaResult) {
      this.metaResult = await loadMeta()
      this.meta = this.metaResult.meta
    }
    return this.metaResult
  }

  private requireMeta(): Meta {
    if (!this.meta) throw new Error('索引元数据尚未加载')
    return this.meta
  }

  private async call(method: string, path: string, body?: unknown): Promise<unknown> {
    const res = await this.sdk.core.fetch(path, {
      method,
      ...(body !== undefined
        ? { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
        : {}),
    })
    if (!res.ok) {
      const detail = await res.text().catch(() => '')
      throw new ApiError(res.status, detail.slice(0, 300))
    }
    if (res.status === 204) return null
    const text = await res.text().catch(() => '')
    if (!text) return null
    try {
      return JSON.parse(text) as unknown
    } catch {
      return null
    }
  }
}

/** LocalAI add-on factory. Only this bridge touches sdk.React. */
export function createAddon(sdk: AddonSdk): Addon {
  defineTags()
  const React = sdk.React
  const Component = function AddonBridge({ page }: { page: string }) {
    const ref = React.useRef<HTMLDivElement>(null)
    React.useEffect(() => {
      if (page !== 'setup' || !ref.current) return undefined
      const app = new App(sdk, ref.current)
      app.mount()
      return () => app.dispose()
    }, [])
    return React.createElement('div', { ref })
  }
  return { Component, components: {}, chatActions: [], dispose() {} }
}
