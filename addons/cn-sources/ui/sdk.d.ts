// LocalAI injects the SDK into the add-on ES module at runtime. There is no
// `import React` in the bundle: `sdk.React` is the host's own React instance,
// used only by the thin mount bridge in index.ts. The page itself is a
// retained-mode native-DOM component tree in a shadow root; it does not use
// `sdk.ui` (the host component kit). See `core/http/react-ui/src/addons/sdk.js`
// in the LocalAI source tree.
//
// Maintained by this add-on (not published upstream): the host front-end is
// plain JS/JSX and ships no .d.ts. These declarations mirror SDK_VERSION = 2
// for the surface this page uses; re-check them if the host bumps the SDK.
// See docs/addon.md.
import type * as React from 'react'

export interface AddonSdk {
  React: typeof React
  core: {
    fetch: typeof fetch
  }
  signal?: AbortSignal
  notify?: {
    info(message: string): void
    success(message: string): void
    warning(message: string): void
    error(message: string): void
  }
}

export type Addon = {
  Component: React.ComponentType<{ page: string }>
  components: Record<string, unknown>
  chatActions: unknown[]
  dispose(): void
}
