// esbuild bundles .css as text via loader: { '.css': 'text' }; the strings are
// adopted into CSSStyleSheet instances at runtime.
declare module '*.css' {
  const css: string
  export default css
}
