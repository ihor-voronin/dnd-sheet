/**
 * Аналітика сім'ї voronin.app: Google Analytics 4 лише зі згоди (voronin.app.brand
 * docs/guide/analytics.md, docs/components/Consent.md; у нас — docs/analytics.md).
 *
 * Банер згоди й GA4 — `/static/consent.js` бренду з `data-pageview="manual"` (index.html): до
 * «Дозволити аналітику» gtag.js не вантажиться зовсім. Перегляди шле сам застосунок: маршрути живуть
 * у хеші й містять id персонажів, токени посилань і дані запуску Telegram, тож у Google іде лише
 * шаблон шляху (`/character/:id`) і загальна назва сторінки (у document.title — імена персонажів).
 *
 * Події (таблиця в analytics.md бренду): `wizard_step` {step}, `character_create`, `pdf_export`,
 * `share_create`; `kb_search` — на сторінках довідника. Ніяких імен, id, текстів. Без згоди — нічого,
 * навіть у чергу.
 */

type Props = Record<string, string | number>;

declare global {
  interface Window {
    gtag?: (...args: unknown[]) => void;
    VoConsent?: { get: () => "granted" | "denied" | null; open: () => void; set: (value: string) => void };
  }
}

/** Загальні назви сторінок за шаблоном шляху. */
const TITLES: Record<string, string> = {
  "/": "Головна",
  "/create": "Створення персонажа",
  "/character/:id": "Лист персонажа",
  "/character/:id/level-up": "Підвищення рівня",
  "/s/:token": "Спільний лист персонажа",
  "/bugs": "Знайшли помилку",
  "/mcp": "ІІ-асистент (MCP)",
  "/404": "Сторінку не знайдено",
};

let current: string | null = null;
let listening = false;

function granted(): boolean {
  return typeof window !== "undefined" && window.VoConsent?.get() === "granted" && typeof window.gtag === "function";
}

function page(path: string): Record<string, string> {
  return { page_location: window.location.origin + path, page_title: TITLES[path] ?? "Лист персонажа D&D 5e" };
}

function sendView(): void {
  if (!current || !granted()) return;
  // `set` — щоб і події на цій сторінці несли шаблон і загальну назву, а не справжню адресу й title.
  window.gtag?.("set", page(current));
  window.gtag?.("event", "page_view", page(current));
}

/** Згоду дали посеред сеансу: consent.js щойно завантажив GA4 — надсилаємо поточну сторінку. */
function listen(): void {
  if (listening || typeof document === "undefined") return;
  listening = true;
  document.addEventListener("vo:consent", (event) => {
    if ((event as CustomEvent<string>).detail === "granted") sendView();
  });
}

export function track(event: string, props?: Props): void {
  if (!granted()) return;
  if (current) window.gtag?.("set", page(current));
  window.gtag?.("event", event, props ?? {});
}

/** Перегляд з шаблоном шляху замість справжньої адреси (у ній можуть бути id й токени). */
export function trackView(path: string): void {
  listen();
  current = path;
  sendView();
}
