/**
 * Помилки всередині застосунку — як сторінки помилок сім'ї voronin.app (voronin.app.brand
 * docs/guide/errors.md): «що сталося + що робити» і дії, без коду замість пояснення.
 *
 * * `NotFound` — маршрут, якого нема: та сама 404, що віддає сервер на невідомій адресі.
 * * `LoadError` — збій запиту: замість тексту помилки на місці — пояснення й «Спробувати ще раз».
 *   Решта екрана лишається, нічого не губиться; на 502/503 (оновлення сайту) — окреме пояснення.
 */
import { ApiError } from "../api";

export function NotFound({ onHome }: { onHome: () => void }) {
  return (
    <section className="status-page" aria-labelledby="status-page-title">
      <div className="status-page__signal" aria-hidden="true" />
      <p className="status-page__eyebrow">Помилка 404</p>
      <h1 id="status-page-title" className="status-page__title">
        Цієї сторінки немає в книзі
      </h1>
      <p className="status-page__lead">
        Можливо, посилання застаріло або в адресі помилка. Довідник і ваші персонажі — на головній.
      </p>
      <div className="status-page__actions">
        <button type="button" className="button button--primary" onClick={onHome}>
          На головну
        </button>
        <button
          type="button"
          className="button"
          onClick={() => (window.history.length > 1 ? window.history.back() : onHome())}
        >
          Назад
        </button>
      </div>
    </section>
  );
}

/** Пояснення для людини: 502/503/504 — сайт оновлюється чи не відповідає, а не «помилка 503». */
export function loadErrorText(error: unknown): string {
  if (error instanceof ApiError && [502, 503, 504].includes(error.status)) {
    return "Сайт саме оновлюється або на мить не відповідає. За хвилину все запрацює.";
  }
  if (error instanceof TypeError) return "Немає звʼязку із сайтом. Перевірте інтернет.";
  return error instanceof Error ? error.message : String(error);
}

export function LoadError({ what, error, onRetry }: { what: string; error: unknown; onRetry: () => void }) {
  return (
    <div className="status status--error load-error" role="alert">
      <p>
        Не вдалося {what}. {loadErrorText(error)}
      </p>
      <button type="button" className="button" onClick={onRetry}>
        Спробувати ще раз
      </button>
    </div>
  );
}
