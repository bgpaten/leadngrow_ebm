/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_HERMES_MODE?: 'mock' | 'live'
  readonly VITE_HERMES_URL?: string
}
interface ImportMeta { readonly env: ImportMetaEnv }
