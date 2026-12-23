// Generated metadata (dist/localai-cn-sources.json) and its fetch chain.
// The generator owns all URLs/mirrors; the add-on only reads this file and
// hands the definitions to LocalAI's own APIs.

export type SourceKind = 'model' | 'backend' | 'addon'

export interface SourceDef {
  kind: SourceKind
  id: string
  name?: string
  format?: string
  url: string
  mirrors?: string[]
}

export interface PluginMarketplaceDef {
  id: string
  name?: string
  url: string
  mirrors?: string[]
}

export interface Meta {
  schemaVersion?: number
  generatedAt?: string
  localaiVersion?: string
  sources?: Record<string, SourceDef>
  pluginMarketplace?: PluginMarketplaceDef
  defaultSourceIdsToDisable?: string[]
  githubProxies?: string[]
}

export interface MetaResult {
  meta: Meta
  url: string
}

const RAW = 'https://raw.githubusercontent.com/shijianjs/localai-cn-sources/main/dist/localai-cn-sources.json'

/** Candidate metadata URLs, first reachable one wins. */
export const META_URLS = [
  `https://gh-proxy.com/${RAW}`,
  'https://cdn.jsdelivr.net/gh/shijianjs/localai-cn-sources@main/dist/localai-cn-sources.json',
  RAW,
]

function errMsg(e: unknown): string {
  return e instanceof Error ? e.message : String(e)
}

/** Fetch the generated metadata with proxy-first fallbacks. */
export async function loadMeta(): Promise<MetaResult> {
  const errors: string[] = []
  for (const url of META_URLS) {
    try {
      const res = await fetch(url, { cache: 'no-store' })
      if (!res.ok) {
        errors.push(`${url} -> HTTP ${res.status}`)
        continue
      }
      const data = (await res.json()) as Meta
      if (!data || typeof data !== 'object' || !data.sources || typeof data.sources !== 'object') {
        errors.push(`${url} -> 元数据缺少 sources`)
        continue
      }
      return { meta: data, url }
    } catch (e) {
      errors.push(`${url} -> ${errMsg(e)}`)
    }
  }
  throw new Error('无法获取索引元数据：' + errors.join('；'))
}
