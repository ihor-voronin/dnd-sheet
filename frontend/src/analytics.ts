/**
 * Аналітика сім'ї voronin.app: Umami на stats.voronin.app (voronin.app.brand docs/guide/analytics.md).
 *
 * Без cookies, без IP, без персональних даних. Скрипт підключає index.html з
 * `data-auto-track="false"`: маршрути застосунку живуть у хеші й містять ідентифікатори персонажів
 * і токени посилань, тож перегляд шле сам застосунок — шаблоном шляху (`/character/:id`).
 * `data-domains` — лише dnd.voronin.app: локально й у тестах нічого не надсилається.
 *
 * Події (таблиця в analytics.md бренду): `wizard-step` {step}, `character-create`, `pdf-export`,
 * `share-create`, `kb-search` (сторінки довідника, без тексту). Ніяких імен, id, текстів.
 */

type Props = Record<string, string | number>;
type Umami = { track: (...args: unknown[]) => void };

declare global {
  interface Window {
    umami?: Umami;
  }
}

/** Скрипт Umami вантажиться з `defer`: що прийшло раніше — чекає, але не довше за ~10 с. */
const pending: ((umami: Umami) => void)[] = [];
let waiting = false;

function send(action: (umami: Umami) => void): void {
  const umami = typeof window === "undefined" ? undefined : window.umami;
  if (umami) {
    action(umami);
    return;
  }
  pending.push(action);
  if (waiting) return;
  waiting = true;
  let tries = 0;
  const timer = window.setInterval(() => {
    tries += 1;
    const ready = window.umami;
    if (ready || tries >= 20) {
      window.clearInterval(timer);
      waiting = false;
      const queued = pending.splice(0);
      if (ready) queued.forEach((item) => item(ready));
    }
  }, 500);
}

export function track(event: string, props?: Props): void {
  send((umami) => (props ? umami.track(event, props) : umami.track(event)));
}

/** Перегляд з шаблоном шляху замість справжньої адреси (у ній можуть бути id й токени). */
export function trackView(path: string): void {
  send((umami) => umami.track((props: Record<string, unknown>) => ({ ...props, url: path })));
}
