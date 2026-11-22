/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** 'bridge' = use leadngrow-bridge on /bridge; anything else = local mock simulation */
  readonly VITE_OFFICE_MODE?: 'mock' | 'bridge'
}
interface ImportMeta { readonly env: ImportMetaEnv }
