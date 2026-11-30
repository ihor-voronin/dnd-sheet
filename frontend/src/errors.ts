/**
 * Помилки фронтенду — у GlitchTip на stats.voronin.app (проєкт dnd-web, Sentry SDK).
 *
 * Лише на dnd.voronin.app: DSN дає сервер у `/api/v1/auth/config` (`errors_dsn`, із секретів продакшну),
 * тож локально й у тестах нічого не надсилається. SDK вантажиться окремим шматком після старту
 * застосунку, щоб не важчав основний бандл. Без персональних даних, без трасування й без Replay
 * (запис сесій бачить текст на сторінці). `VITE_RELEASE` — git sha збірки (Dockerfile, `GIT_SHA`).
 */
import { fetchAuthConfig } from "./api";

export const PRODUCTION_HOST = "dnd.voronin.app";

export interface ErrorOptions {
  dsn: string;
  release?: string;
  environment: "production";
  sendDefaultPii: false;
  tracesSampleRate: 0;
}

export function errorOptions(dsn: string | null | undefined, release: string | undefined): ErrorOptions | null {
  if (!dsn) return null;
  return { dsn, release: release || undefined, environment: "production", sendDefaultPii: false, tracesSampleRate: 0 };
}

export async function startErrorReporting(
  hostname: string = window.location.hostname,
  config: () => Promise<{ errors_dsn?: string | null }> = fetchAuthConfig,
  release: string | undefined = import.meta.env.VITE_RELEASE,
): Promise<boolean> {
  if (hostname !== PRODUCTION_HOST) return false;
  let options: ErrorOptions | null;
  try {
    options = errorOptions((await config()).errors_dsn, release);
  } catch {
    return false;
  }
  if (!options) return false;
  const Sentry = await import("@sentry/react");
  Sentry.init(options);
  return true;
}
