// Source-switching logic, mirroring scripts/apply_sources.py in the browser.
// Uses the same LocalAI APIs: /api/library/sources and /api/plugins/marketplaces.

import type { Meta, PluginMarketplaceDef, SourceDef, SourceKind } from './meta'

export type Format = 'auto' | 'gallery' | 'library'

export interface SourceInfo {
  id: string
  kind: string
  name?: string
  url?: string
  format?: string
  mirrors?: string[]
  enabled?: boolean
  suspended?: boolean
  default?: boolean
  removed?: boolean
}

export interface MarketplaceInfo {
  id: string
  name?: string
  location?: string
  enabled?: boolean
  active?: boolean
  default?: boolean
  suspended?: boolean
  lastError?: string
}

export interface SourcePayload {
  kind: SourceKind
  id: string
  name: string
  url: string
  format?: string
  mirrors?: string[]
}

export interface HostApi {
  call(method: string, path: string, body?: unknown): Promise<unknown>
}

export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(`HTTP ${status}: ${message}`)
    this.name = 'ApiError'
    this.status = status
  }
}

const CN_IDS = [
  'localai-cn-models',
  'localai-cn-models-library',
  'localai-cn-backends',
  'localai-cn-backends-library',
  'localai-cn-addons',
]

/** auto: a build that defaults to the model library has official-models on. */
export function detectFormat(existing: SourceInfo[], requested: Format): 'gallery' | 'library' {
  if (requested === 'gallery' || requested === 'library') return requested
  const map = new Map(existing.map((s) => [s.id, s]))
  const libDefault = Boolean(
    map.get('official-models')?.enabled ||
    map.get('official-backends')?.enabled ||
    map.get('localai-cn-models-library')?.enabled,
  )
  return libDefault ? 'library' : 'gallery'
}

/** Pick the mirrored sources for the detected format; skip add-ons when keeping official. */
export function chooseSources(meta: Meta, fmt: 'gallery' | 'library', keepOfficial: boolean): SourceDef[] {
  const sources = meta.sources || {}
  const keys = [fmt === 'library' ? 'modelsLibrary' : 'models', 'backends', 'addons']
  const out: SourceDef[] = []
  for (const key of keys) {
    const src = sources[key]
    if (!src) continue
    if (keepOfficial && src.kind === 'addon') continue
    out.push(src)
  }
  return out
}

export function desiredPayload(src: SourceDef): SourcePayload {
  const payload: SourcePayload = {
    kind: src.kind,
    id: src.id,
    name: src.name || src.id,
    url: src.url,
  }
  if (src.kind === 'model' || src.kind === 'backend') {
    payload.format = src.format || 'gallery'
    if (src.mirrors && src.mirrors.length) payload.mirrors = src.mirrors
  }
  return payload
}

function seg(id: string): string {
  return encodeURIComponent(id)
}

function errMsg(e: unknown): string {
  return e instanceof Error ? e.message : String(e)
}

export async function listSources(api: HostApi): Promise<SourceInfo[]> {
  const data = (await api.call('GET', '/api/library/sources')) as { sources?: SourceInfo[] } | null
  return Array.isArray(data?.sources) ? data.sources : []
}

export async function listMarketplaces(api: HostApi): Promise<MarketplaceInfo[]> {
  const data = (await api.call('GET', '/api/plugins/marketplaces')) as { marketplaces?: MarketplaceInfo[] } | null
  return Array.isArray(data?.marketplaces) ? data.marketplaces : []
}

/** Toggle one library source on/off (used by the per-card enable switch). */
export async function setSourceEnabled(api: HostApi, id: string, enabled: boolean): Promise<void> {
  await api.call('POST', `/api/library/sources/${seg(id)}/${enabled ? 'enable' : 'disable'}`)
}

/** Toggle one plugin marketplace on/off (used by the per-card enable switch). */
export async function setMarketplaceEnabled(api: HostApi, id: string, enabled: boolean): Promise<void> {
  await api.call('PUT', `/api/plugins/marketplaces/${seg(id)}`, { enabled })
}

/** Switch LocalAI to the mirrored indexes (mirrors apply_sources.py). */
export async function applyCn(
  api: HostApi,
  meta: Meta,
  opts: { format: Format; keepOfficial: boolean },
): Promise<string[]> {
  const steps: string[] = []
  const existing = await listSources(api)
  const map = new Map(existing.map((s) => [s.id, s]))
  const fmt = detectFormat(existing, opts.format)
  const desired = chooseSources(meta, fmt, opts.keepOfficial)

  const disableIds = (meta.defaultSourceIdsToDisable || [])
    .filter((id) => !(opts.keepOfficial && id === 'official'))
  disableIds.push(...(fmt === 'library'
    ? ['localai-cn-models', 'localai-cn-backends-library']
    : ['localai-cn-models-library', 'localai-cn-backends-library']))
  steps.push(`索引格式：${fmt === 'library' ? 'library' : 'gallery'}（${opts.format === 'auto' ? '自动检测' : '手动指定'}）`)

  for (const id of disableIds) {
    const src = map.get(id)
    if (src && src.enabled) {
      await api.call('POST', `/api/library/sources/${seg(id)}/disable`)
      steps.push(`已停用官方源 ${id}`)
    }
  }

  for (const src of desired) {
    const payload = desiredPayload(src)
    const id = src.id
    let current = map.get(id)
    try {
      if (current && current.url !== src.url) {
        await api.call('DELETE', `/api/library/sources/${seg(id)}`)
        current = undefined
      }
      if (!current) {
        try {
          await api.call('POST', '/api/library/sources', payload)
          steps.push(`已添加源 ${id}（${src.kind}）`)
        } catch (e) {
          if (!(e instanceof ApiError) || e.status !== 409) throw e
          if (src.kind !== 'addon') {
            await api.call('PUT', `/api/library/sources/${seg(id)}`, { mirrors: src.mirrors || [] })
          }
          await api.call('POST', `/api/library/sources/${seg(id)}/enable`)
          steps.push(`源 ${id} 已存在，已更新并启用`)
        }
      } else {
        if (src.kind !== 'addon') {
          await api.call('PUT', `/api/library/sources/${seg(id)}`, { mirrors: src.mirrors || [] })
        }
        if (!current.enabled) {
          await api.call('POST', `/api/library/sources/${seg(id)}/enable`)
        }
        steps.push(`已更新源 ${id}（${src.kind}）`)
      }
    } catch (e) {
      throw new Error(`配置源 ${id} 失败：${errMsg(e)}`)
    }
  }

  await applyMarketplace(api, meta.pluginMarketplace, opts.keepOfficial, steps)
  return steps
}

async function applyMarketplace(
  api: HostApi,
  pm: PluginMarketplaceDef | undefined,
  keepOfficial: boolean,
  steps: string[],
): Promise<void> {
  if (!pm || !pm.url) return
  const mid = pm.id || 'localai-cn'
  try {
    const mps = await listMarketplaces(api)
    const byId = new Map(mps.map((m) => [m.id, m]))
    if (!keepOfficial && byId.get('localai')?.enabled) {
      await api.call('PUT', '/api/plugins/marketplaces/localai', { enabled: false })
      steps.push('已停用官方插件 marketplace：localai')
    }
    let cur = byId.get(mid)
    if (cur && cur.location !== pm.url) {
      await api.call('DELETE', `/api/plugins/marketplaces/${seg(mid)}`)
      cur = undefined
    }
    if (!cur) {
      await api.call('POST', '/api/plugins/marketplaces', { source: pm.url, id: mid })
      steps.push(`已添加插件 marketplace：${mid}`)
    } else {
      if (!cur.enabled) {
        await api.call('PUT', `/api/plugins/marketplaces/${seg(mid)}`, { enabled: true })
      }
      await api.call('POST', `/api/plugins/marketplaces/${seg(mid)}/refresh`)
      steps.push(`已刷新插件 marketplace：${mid}`)
    }
  } catch (e) {
    steps.push(`插件 marketplace 配置警告：${errMsg(e)}`)
  }
}

/** Disable the mirrored sources and re-enable the shipped defaults for this build. */
export async function restoreOfficial(api: HostApi, _meta: Meta): Promise<string[]> {
  const steps: string[] = []
  const existing = await listSources(api)
  const map = new Map(existing.map((s) => [s.id, s]))
  const fmt = detectFormat(existing, 'auto')

  for (const id of CN_IDS) {
    const src = map.get(id)
    if (src && src.enabled) {
      await api.call('POST', `/api/library/sources/${seg(id)}/disable`)
      steps.push(`已停用国内源 ${id}`)
    }
  }

  const defaults = fmt === 'library'
    ? ['official-models', 'official-backends', 'official']
    : ['localai', 'localai-backends', 'official']
  for (const id of defaults) {
    const src = map.get(id)
    if (src && !src.enabled) {
      await api.call('POST', `/api/library/sources/${seg(id)}/enable`)
      steps.push(`已恢复官方源 ${id}`)
    }
  }

  try {
    const mps = await listMarketplaces(api)
    const byId = new Map(mps.map((m) => [m.id, m]))
    const official = byId.get('localai')
    if (official) {
      if (!official.enabled) {
        await api.call('PUT', '/api/plugins/marketplaces/localai', { enabled: true })
      }
      await api.call('POST', '/api/plugins/marketplaces/localai/refresh')
      steps.push('已恢复官方插件 marketplace：localai')
    }
    const cn = byId.get('localai-cn')
    if (cn && cn.enabled) {
      await api.call('PUT', '/api/plugins/marketplaces/localai-cn', { enabled: false })
      steps.push('已停用国内插件 marketplace：localai-cn')
    }
  } catch (e) {
    steps.push(`插件 marketplace 恢复警告：${errMsg(e)}`)
  }
  return steps
}
