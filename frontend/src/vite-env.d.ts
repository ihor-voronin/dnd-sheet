/// <reference types="vite/client" />

/** Змінні збірки (Vite). */
interface ImportMetaEnv {
  /** Git sha збірки (Dockerfile, `GIT_SHA`) — реліз у помилках: src/errors.ts. */
  readonly VITE_RELEASE?: string;
}
