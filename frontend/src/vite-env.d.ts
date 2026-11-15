/// <reference types="vite/client" />

declare module "*.css" {}

interface ImportMetaEnv {
  readonly VITE_BACKEND_URL?: string;
  readonly VITE_CLERK_PUBLISHABLE_KEY?: string;
  readonly REACT_APP_BACKEND_URL?: string;
  readonly REACT_APP_CLERK_PUBLISHABLE_KEY?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
