// Setup page: one-click switch between the shipped official sources and the
// mirrored localai-cn-* sources, plus a grouped card view of every source with
// an enable switch, info tooltip and URL link. Retained mode: chrome nodes are
// built once; the dynamic card area is rebuilt only on refresh / toggle.

import { el, icon, infoTip, setText, setClass } from '../shared/dom'
import type { MetaResult } from '../domain/meta'
import type { Format, MarketplaceInfo, SourceInfo } from '../domain/apply'

export interface SetupHost {
  loadMeta(): Promise<MetaResult>
  listSources(): Promise<SourceInfo[]>
  listMarketplaces(): Promise<MarketplaceInfo[]>
  apply(opts: { format: Format; keepOfficial: boolean }): Promise<string[]>
  restore(): Promise<string[]>
  setSourceEnabled(id: string, enabled: boolean): Promise<void>
  setMarketplaceEnabled(id: string, enabled: boolean): Promise<void>
}

interface CardGroup<T> {
  key: string
  title: string
  icon: string
  officialOrder: string[]
  partnerOf: (official: T) => string
}

const GROUPS: CardGroup<SourceInfo>[] = [
  {
    key: 'model',
    title: '模型',
    icon: 'lucide:database',
    officialOrder: ['localai', 'official-models'],
    partnerOf: (s) => s.id === 'localai' ? 'localai-cn-models' : 'localai-cn-models-library',
  },
  {
    key: 'backend',
    title: '推理引擎',
    icon: 'lucide:cpu',
    officialOrder: ['localai-backends', 'official-backends'],
    partnerOf: (s) => s.id === 'localai-backends' ? 'localai-cn-backends' : 'localai-cn-backends-library',
  },
  {
    key: 'addon',
    title: '附加组件',
    icon: 'lucide:puzzle',
    officialOrder: ['official'],
    partnerOf: () => 'localai-cn-addons',
  },
]

const OFFICIAL_IDS = [
  'localai', 'official-models', 'localai-backends', 'official-backends', 'official',
]

function ours(id: string): boolean {
  return id.startsWith('localai-cn')
}

function shipped(s: SourceInfo): boolean {
  return Boolean(s.default) || OFFICIAL_IDS.includes(s.id)
}

function active(s: SourceInfo): boolean {
  return Boolean(s.enabled && !s.suspended)
}

/** Official first, its CN mirror immediately after, then other same-kind sources. */
function orderSources<T extends { id: string; default?: boolean }>(
  items: T[],
  officialOrder: string[],
  partnerOf: (official: T) => string,
  isCn: (item: T) => boolean,
  isOfficial: (item: T) => boolean,
): T[] {
  const byId = new Map(items.map((x) => [x.id, x]))
  const used = new Set<string>()
  const out: T[] = []
  const take = (x: T | undefined) => {
    if (x && !used.has(x.id)) { used.add(x.id); out.push(x) }
  }
  for (const oid of officialOrder) {
    const official = byId.get(oid)
    if (!official) continue
    take(official)
    take(byId.get(partnerOf(official)))
  }
  for (const x of items) if (isOfficial(x)) take(x)
  for (const x of items) if (isCn(x)) take(x)
  for (const x of items) take(x)
  return out
}

function describeSource(s: SourceInfo): string {
  const origin = ours(s.id) ? '国内镜像源' : (shipped(s) ? 'LocalAI 官方源' : '第三方源')
  const kindName = s.kind === 'model' ? '模型库'
    : s.kind === 'backend' ? '推理引擎（后端）'
      : s.kind === 'addon' ? '附加组件' : s.kind
  const fmt = s.format ? `，${s.format} 格式` : ''
  let detail = ''
  if (ours(s.id)) {
    if (s.kind === 'model') {
      detail = '模型文件优先走 ModelScope（sha256 校验一致），其余走 hf-mirror，GitHub 资源经 gh-proxy 代理。'
    } else if (s.kind === 'backend') {
      detail = 'OCI 镜像走 DaoCloud 白名单（不改动 digest / policy），索引经 gh-proxy 代理。'
    } else {
      detail = '保留 digest 与签名策略，仅将 registry host 替换为 DaoCloud 镜像。'
    }
  } else if (shipped(s)) {
    detail = 'LocalAI 随版本自带的默认索引。'
  } else {
    detail = '用户自行添加的第三方源。'
  }
  const mirrors = s.mirrors?.length ? ` 配有 ${s.mirrors.length} 个备用镜像。` : ''
  return `${origin} · ${kindName}${fmt}。${detail}${mirrors}`
}

function describeMarketplace(m: MarketplaceInfo): string {
  const cn = ours(m.id)
  const origin = cn ? '国内镜像插件市场' : (m.default ? 'LocalAI 官方插件市场' : '第三方插件市场')
  const detail = cn
    ? 'git-subdir 源经 gh-proxy 代理，sha 与 path 原样保留。'
    : 'LocalAI 自带的 Claude Code plugin format marketplace。'
  return `${origin}。${detail}`
}

/** An <a> chip: hover shows the full URL in a bubble, click opens it. */
function urlTag(url: string): HTMLElement | null {
  if (!url) return null
  let host = url
  try { host = new URL(url).host } catch { /* keep raw */ }
  const link = el('a', {
    class: 'ish-tag ish-tag--url',
    href: url,
    target: '_blank',
    rel: 'noreferrer',
    title: url,
    'aria-label': `打开 ${url}`,
  }, icon('lucide:external-link'), host)
  const bubble = el('span', { class: 'ish-tip__bubble ish-tip__bubble--url', role: 'tooltip' }, url)
  return el('span', { class: 'ish-tip ish-tip--url' }, link, bubble)
}

/** Toggle switch bound to a real enable/disable action. */
function enableSwitch(on: boolean, title: string, onChange: (next: boolean) => void): HTMLElement {
  const input = el('input', {
    type: 'checkbox',
    class: 'ish-switch__input',
    checked: on,
    'aria-label': title,
    title,
    onChange: () => onChange(input.checked),
  })
  const track = el('span', { class: 'ish-switch__track' }, el('span', { class: 'ish-switch__thumb' }))
  return el('label', { class: 'ish-switch', title }, input, track)
}

export class SetupView {
  readonly root: HTMLElement
  private readonly summaryChip: HTMLElement
  private readonly formatSelect: HTMLSelectElement
  private readonly keepOfficialCheck: HTMLInputElement
  private readonly applyBtn: HTMLButtonElement
  private readonly refreshBtn: HTMLButtonElement
  private readonly restoreBtn: HTMLButtonElement
  private readonly statusList: HTMLElement
  private readonly log: HTMLElement
  private readonly metaNote: HTMLElement
  private readonly host: SetupHost
  private busy = false
  private metaReady = false
  private lines: string[] = []
  private lastSources: SourceInfo[] = []
  private lastMarketplaces: MarketplaceInfo[] = []

  constructor(host: SetupHost) {
    this.host = host
    this.summaryChip = el('span', { class: 'ish-chip ish-chip--muted' }, '读取中')
    this.formatSelect = el('select', { class: 'ish-select', 'aria-label': '索引格式' },
      el('option', { value: 'auto' }, '自动检测（推荐）'),
      el('option', { value: 'gallery' }, 'gallery 格式'),
      el('option', { value: 'library' }, 'library 格式'))
    this.keepOfficialCheck = el('input', { type: 'checkbox' })
    this.applyBtn = el('button', { type: 'button', class: 'ish-btn ish-btn--primary',
      title: '把模型、后端、附加组件与插件 marketplace 切换到国内镜像索引',
      onClick: () => { void this.apply() } },
      icon('lucide:rocket'), '一键切换国内源')
    this.refreshBtn = el('button', { type: 'button', class: 'ish-btn',
      title: '重新读取当前源与插件 marketplace 状态',
      onClick: () => { void this.refresh() } },
      icon('lucide:refresh-cw'), '刷新状态')
    this.restoreBtn = el('button', { type: 'button', class: 'ish-btn ish-btn--danger',
      title: '停用国内镜像源并恢复 LocalAI 自带官方源',
      onClick: () => { void this.restore() } },
      icon('lucide:undo-2'), '恢复官方默认源')
    this.statusList = el('ish-status', { class: 'ish-status' })
    this.log = el('pre', { class: 'ish-setup__log ish-hidden' })
    this.metaNote = el('p', { class: 'ish-meta' }, '正在获取索引元数据 …')

    const notes = el('ul', { class: 'ish-setup__notes' },
      el('li', {}, '切换后需要重启 LocalAI，模型库与后端库列表才会刷新；附加组件目录与插件 marketplace 会即时生效。'),
      el('li', {}, '索引里的模型基础配置已内联，模型文件优先走 ModelScope（sha256 校验一致），其余走 hf-mirror；GitHub 资源经 gh-proxy 代理。'),
      el('li', {}, '后端与附加组件 OCI 镜像走 DaoCloud 镜像（白名单命中才改写），不改 digest / policy 字段。'),
      el('li', {}, '插件 marketplace 的 inspect / install 需要 LocalAI 容器内有 git；v5.2.0 官方镜像未自带，可用仓库里的 Dockerfile.localai-with-git。'))

    this.root = el('ish-setup', { class: 'ish-setup' },
      el('div', { class: 'ish-section__head' },
        el('h2', { class: 'ish-section__title' }, '切换国内源'),
        this.summaryChip),
      el('p', { class: 'ish-muted' },
        '调用 LocalAI 自带的 /api/library/sources 与 /api/plugins/marketplaces 接口：停用官方默认源，添加带 mirrors 的 localai-cn-* 源，并把插件 marketplace 切到 localai-cn。'),
      el('div', { class: 'ish-setup__options' },
        el('div', { class: 'ish-field' },
          el('label', { class: 'ish-field__label' }, '索引格式',
            infoTip('LocalAI v5.2 默认读 gallery 格式；master / 新版本默认读 library 格式。自动检测会按当前启用的官方源判断。')),
          this.formatSelect),
        el('label', { class: 'ish-setup__toggle' },
          this.keepOfficialCheck, '保留官方附加组件与插件源')),
      el('div', { class: 'ish-actions' }, this.applyBtn, this.refreshBtn, this.restoreBtn),
      this.statusList,
      el('div', { class: 'ish-setup__log-wrap' }, this.log),
      this.metaNote,
      el('div', { class: 'ish-setup__links' },
        el('a', { class: 'ish-link', href: 'https://github.com/shijianjs/localai-cn-sources',
          target: '_blank', rel: 'noreferrer' }, icon('lucide:github'), 'GitHub 仓库'),
        el('a', { class: 'ish-link', href: 'https://shijianjs.github.io/localai-cn-sources/',
          target: '_blank', rel: 'noreferrer' }, icon('lucide:book-open'), '项目文档')),
      notes)

    this.applyBtn.disabled = true
    this.restoreBtn.disabled = true
  }

  /** Load metadata and the first status snapshot. */
  async init(): Promise<void> {
    this.setLog('正在获取索引元数据 …')
    try {
      const { meta, url } = await this.host.loadMeta()
      this.metaReady = true
      this.applyBtn.disabled = false
      this.restoreBtn.disabled = false
      const parts = [`元数据：${url}`]
      if (meta.generatedAt) parts.push(`生成于 ${meta.generatedAt}`)
      if (meta.localaiVersion) parts.push(`目标 LocalAI ${meta.localaiVersion}`)
      setText(this.metaNote, parts.join(' · '))
      this.pushLog('元数据已加载。')
    } catch (e) {
      setText(this.metaNote, '元数据加载失败：' + errMsg(e))
      this.pushLog('元数据加载失败：' + errMsg(e))
    }
    await this.refresh()
  }

  /** Reload current sources and plugin marketplaces. */
  async refresh(): Promise<void> {
    try {
      const [sources, marketplaces] = await Promise.all([
        this.host.listSources(),
        this.host.listMarketplaces().catch(() => [] as MarketplaceInfo[]),
      ])
      this.lastSources = sources
      this.lastMarketplaces = marketplaces
      this.renderStatus(sources, marketplaces)
    } catch (e) {
      this.pushLog('读取状态失败：' + errMsg(e))
    }
  }

  async apply(): Promise<void> {
    if (this.busy || !this.metaReady) return
    this.busy = true
    this.setBusy(true)
    this.lines = []
    this.setLog('正在切换国内源 …')
    try {
      const steps = await this.host.apply({
        format: this.formatSelect.value as Format,
        keepOfficial: this.keepOfficialCheck.checked,
      })
      this.lines.push(...steps)
      this.pushLog('完成。重启 LocalAI 后模型库与后端库列表才会刷新；附加组件与插件 marketplace 即时生效。')
      await this.refresh()
    } catch (e) {
      this.pushLog('失败：' + errMsg(e))
    } finally {
      this.busy = false
      this.setBusy(false)
    }
  }

  async restore(): Promise<void> {
    if (this.busy || !this.metaReady) return
    this.busy = true
    this.setBusy(true)
    this.lines = []
    this.setLog('正在恢复官方默认源 …')
    try {
      const steps = await this.host.restore()
      this.lines.push(...steps)
      this.pushLog('已恢复官方源。重启 LocalAI 后生效。')
      await this.refresh()
    } catch (e) {
      this.pushLog('失败：' + errMsg(e))
    } finally {
      this.busy = false
      this.setBusy(false)
    }
  }

  private setBusy(on: boolean): void {
    this.applyBtn.disabled = on || !this.metaReady
    this.restoreBtn.disabled = on || !this.metaReady
    this.refreshBtn.disabled = on
    this.formatSelect.disabled = on
    this.keepOfficialCheck.disabled = on
    this.statusList.classList.toggle('ish-status--busy', on)
  }

  private async toggleSource(s: SourceInfo, next: boolean): Promise<void> {
    if (this.busy) return
    this.busy = true
    this.setBusy(true)
    try {
      await this.host.setSourceEnabled(s.id, next)
      this.pushLog(`${next ? '已启用' : '已停用'}源 ${s.name || s.id}`)
      await this.refresh()
    } catch (e) {
      this.pushLog(`切换 ${s.name || s.id} 失败：${errMsg(e)}`)
      this.renderStatus(this.lastSources, this.lastMarketplaces)
    } finally {
      this.busy = false
      this.setBusy(false)
    }
  }

  private async toggleMarketplace(m: MarketplaceInfo, next: boolean): Promise<void> {
    if (this.busy) return
    this.busy = true
    this.setBusy(true)
    try {
      await this.host.setMarketplaceEnabled(m.id, next)
      this.pushLog(`${next ? '已启用' : '已停用'}插件 marketplace ${m.id}`)
      await this.refresh()
    } catch (e) {
      this.pushLog(`切换插件 marketplace ${m.id} 失败：${errMsg(e)}`)
      this.renderStatus(this.lastSources, this.lastMarketplaces)
    } finally {
      this.busy = false
      this.setBusy(false)
    }
  }

  private renderStatus(sources: SourceInfo[], marketplaces: MarketplaceInfo[]): void {
    const cnOn = sources.some((s) => ours(s.id) && active(s))
    const officialOn = sources.some((s) => shipped(s) && active(s)
      && (s.kind === 'model' || s.kind === 'backend' || s.kind === 'addon'))

    setText(this.summaryChip, cnOn && !officialOn ? '国内镜像已启用' : (!cnOn ? '当前为官方源' : '混合状态'))
    setClass(this.summaryChip, 'ish-chip--ok', cnOn && !officialOn)
    setClass(this.summaryChip, 'ish-chip--muted', !cnOn)
    setClass(this.summaryChip, 'ish-chip--warn', cnOn && officialOn)

    this.statusList.replaceChildren()

    for (const g of GROUPS) {
      const items = sources.filter((s) => s.kind === g.key)
      const ordered = orderSources(items, g.officialOrder, g.partnerOf,
        (s) => ours(s.id), (s) => shipped(s))
      this.statusList.append(this.groupBlock(g.title, g.icon, ordered,
        (s) => this.sourceCard(s)))
    }

    const mpOrdered = orderSources<MarketplaceInfo>(
      marketplaces, ['localai'], () => 'localai-cn',
      (m) => ours(m.id), (m) => Boolean(m.default) || m.id === 'localai',
    )
    this.statusList.append(this.groupBlock('插件 marketplace', 'lucide:plug', mpOrdered,
      (m) => this.marketplaceCard(m)))
  }

  private groupBlock<T>(
    title: string,
    ico: string,
    items: T[],
    render: (item: T) => HTMLElement,
  ): HTMLElement {
    const head = el('div', { class: 'ish-group__head' },
      icon(ico), el('span', { class: 'ish-group__title' }, title),
      el('span', { class: 'ish-group__count' }, String(items.length)))
    const grid = el('div', { class: 'ish-group__grid' })
    if (!items.length) {
      grid.append(el('div', { class: 'ish-empty ish-empty--sm' },
        el('p', { class: 'ish-empty__text' }, '暂无该类别的源。')))
    } else {
      for (const item of items) grid.append(render(item))
    }
    return el('section', { class: 'ish-group' }, head, grid)
  }

  private sourceCard(s: SourceInfo): HTMLElement {
    const on = active(s)
    const cn = ours(s.id)
    const official = shipped(s)
    const originTag = cn ? '国内' : (official ? '官方' : '其他')
    const originCls = cn ? 'ish-tag--ok' : (official ? 'ish-tag--accent' : 'ish-tag--muted')
    const tags = el('div', { class: 'ish-card__tags' },
      el('span', { class: 'ish-tag ' + (on ? 'ish-tag--ok' : 'ish-tag--muted') }, on ? '已启用' : '已停用'),
      el('span', { class: 'ish-tag ' + originCls }, originTag),
      s.format ? el('span', { class: 'ish-tag ish-tag--muted' }, s.format) : null,
      urlTag(s.url || ''))

    return el('article', { class: 'ish-card' + (on ? '' : ' ish-card--off') },
      el('div', { class: 'ish-card__head' },
        el('h3', { class: 'ish-card__title' }, s.name || s.id),
        infoTip(describeSource(s)),
        el('span', { class: 'ish-card__switch' },
          enableSwitch(on, `${on ? '停用' : '启用'} ${s.name || s.id}`,
            (next) => { void this.toggleSource(s, next) }))),
      tags)
  }

  private marketplaceCard(m: MarketplaceInfo): HTMLElement {
    const on = Boolean(m.enabled ?? m.active)
    const cn = ours(m.id)
    const originTag = cn ? '国内' : (m.default ? '官方' : '其他')
    const originCls = cn ? 'ish-tag--ok' : (m.default ? 'ish-tag--accent' : 'ish-tag--muted')
    const title = m.name && m.name !== 'localai' ? m.name : m.id
    const tags = el('div', { class: 'ish-card__tags' },
      el('span', { class: 'ish-tag ' + (on ? 'ish-tag--ok' : 'ish-tag--muted') }, on ? '已启用' : '已停用'),
      el('span', { class: 'ish-tag ' + originCls }, originTag),
      urlTag(m.location || ''),
      m.lastError ? el('span', { class: 'ish-tag ish-tag--error', title: m.lastError }, '刷新失败') : null)

    return el('article', { class: 'ish-card' + (on ? '' : ' ish-card--off') },
      el('div', { class: 'ish-card__head' },
        el('h3', { class: 'ish-card__title' }, title),
        infoTip(describeMarketplace(m)),
        el('span', { class: 'ish-card__switch' },
          enableSwitch(on, `${on ? '停用' : '启用'}插件市场 ${m.id}`,
            (next) => { void this.toggleMarketplace(m, next) }))),
      tags)
  }

  private pushLog(line: string): void {
    this.lines.push(line)
    this.setLog(this.lines.join('\n'))
  }

  private setLog(text: string): void {
    setText(this.log, text)
    setClass(this.log, 'ish-hidden', !text)
  }
}

function errMsg(e: unknown): string {
  return e instanceof Error ? e.message : String(e)
}
