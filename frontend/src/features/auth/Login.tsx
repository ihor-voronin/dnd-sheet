/**
 * Вхід через Telegram.
 *
 * Віджет Telegram (https://core.telegram.org/widgets/login) — це скрипт, який
 * сам малює кнопку й після підтвердження в Telegram викликає нашу функцію з
 * даними користувача й підписом. Підпис перевіряє сервер; браузер лише
 * передає дані як є. Віджет працює тільки на домені, прив'язаному до бота
 * через BotFather (`/setdomain`), тому на localhost є вхід для розробки —
 * якщо сервер його дозволив.
 *
 * Коли сервер каже `login: "id"`, замість віджета — одна кнопка «Увійти через id.voronin.app»:
 * браузер іде на `/api/v1/auth/login`, а звідти на id і назад на ту саму сторінку. Чому вхід не
 * вдався, сервер повідомляє параметром `?login_error=` у адресі повернення.
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";

import type { AuthUser } from "../../api";
import { fetchAuthConfig, idLoginUrl, loginDev, loginTelegram } from "../../api";

/** Перехід на іншу адресу (вхід через id); у тестах підміняється. */
export const loginNavigation = {
  go(url: string) {
    window.location.assign(url);
  },
};

/** Що сказати, коли сервер повернув `?login_error=`. */
const LOGIN_ERRORS: Record<string, string> = {
  no_account: "Спершу увійдіть на сайті dnd.voronin.app, а тоді поверніться сюди: новий акаунт тут не створюється.",
  cancelled: "Вхід скасовано.",
};

/** Прочитати й прибрати `?login_error=` з адреси: після перезавантаження повідомлення не повторюється. */
function takeLoginError(): string | null {
  const params = new URLSearchParams(window.location.search);
  const code = params.get("login_error");
  if (!code) return null;
  params.delete("login_error");
  const query = params.toString();
  window.history.replaceState(
    window.history.state,
    "",
    `${window.location.pathname}${query ? `?${query}` : ""}${window.location.hash}`,
  );
  return LOGIN_ERRORS[code] ?? "Вхід не вдався, спробуйте ще раз.";
}

let loginErrorRead = false;
let loginError: string | null = null;

/** `?login_error=` читається один раз на завантаження сторінки (сервер повертає браузер повним переходом). */
function pendingLoginError(): string | null {
  if (!loginErrorRead) {
    loginErrorRead = true;
    loginError = takeLoginError();
  }
  return loginError;
}

/** Сюди повернутися після входу через id: та сама сторінка. */
function currentPath(): string {
  return `${window.location.pathname}${window.location.search}${window.location.hash}` || "/";
}

/**
 * Одразу на id.voronin.app — так поводяться всі кнопки «Увійти» в режимі `id` (верхня панель,
 * головна, панель входу); `next` — куди повернутися, типово та сама сторінка.
 */
export function signInThroughId(next: string = currentPath(), existingOnly = false): void {
  loginNavigation.go(idLoginUrl(next, existingOnly));
}

declare global {
  interface Window {
    onTelegramAuth?: (user: Record<string, unknown>) => void;
  }
}

function TelegramButton({
  bot,
  existingOnly,
  onDone,
}: {
  bot: string;
  existingOnly: boolean;
  onDone: (error: string | null) => void;
}) {
  const holder = useRef<HTMLDivElement>(null);

  useEffect(() => {
    window.onTelegramAuth = (user) => {
      loginTelegram(user, existingOnly)
        .then(() => onDone(null))
        .catch((failure: unknown) => onDone(failure instanceof Error ? failure.message : String(failure)));
    };
    const script = document.createElement("script");
    script.src = "https://telegram.org/js/telegram-widget.js?22";
    script.async = true;
    script.setAttribute("data-telegram-login", bot);
    script.setAttribute("data-size", "large");
    script.setAttribute("data-radius", "6");
    script.setAttribute("data-onauth", "onTelegramAuth(user)");
    // Галочка «дозволити боту писати»: без неї бот не зможе надіслати новому гравцеві вітання.
    if (!existingOnly) script.setAttribute("data-request-access", "write");
    holder.current?.appendChild(script);
    const target = holder.current;
    return () => {
      delete window.onTelegramAuth;
      if (target) target.innerHTML = "";
    };
  }, [bot, existingOnly, onDone]);

  return <div ref={holder} className="login-telegram" />;
}

/**
 * `existingOnly` — екран дозволу застосунку: увійти може лише той, хто вже має
 * акаунт на сайті; новий акаунт тут не заводиться. `idReason` — пояснення для входу
 * через id.voronin.app (без згадки про Telegram); без нього — `reason`.
 * `secondary` — на екрані вже є основна кнопка входу (головна): кнопка id без малинової
 * заливки, бо заливка одна на екран (сім'я voronin.app).
 */
export function LoginPanel({
  reason,
  idReason,
  existingOnly = false,
  secondary = false,
}: {
  reason?: string;
  idReason?: string;
  existingOnly?: boolean;
  secondary?: boolean;
}) {
  const queryClient = useQueryClient();
  const config = useQuery({ queryKey: ["auth-config"], queryFn: fetchAuthConfig, staleTime: Infinity });
  const [error, setError] = useState<string | null>(pendingLoginError);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);

  function done(failure: string | null) {
    setError(failure);
    if (!failure) void queryClient.invalidateQueries();
  }

  async function devLogin() {
    setBusy(true);
    try {
      await loginDev(name, existingOnly);
      done(null);
    } catch (failure) {
      done(failure instanceof Error ? failure.message : String(failure));
    } finally {
      setBusy(false);
    }
  }

  const data = config.data;
  const viaId = data?.login === "id";
  return (
    <section className="login">
      <h2>Вхід</h2>
      <p className="lead">
        {viaId
          ? (idReason ??
            reason ??
            "Увійдіть, щоб створювати персонажів. Вони зберігаються на сервері й доступні з будь-якого пристрою.")
          : (reason ??
            "Увійдіть через Telegram, щоб створювати персонажів. Вони зберігаються на сервері й доступні з будь-якого пристрою.")}
      </p>
      {viaId ? (
        <div className="login-id">
          <button
            type="button"
            className={secondary ? "button" : "button button--primary"}
            onClick={() => signInThroughId(currentPath(), existingOnly)}
          >
            Увійти через id.voronin.app
          </button>
          <p className="hint">Telegram чи Google — один акаунт для всіх сайтів voronin.app.</p>
        </div>
      ) : data?.telegram_ready && data.telegram_bot ? (
        <TelegramButton bot={data.telegram_bot} existingOnly={existingOnly} onDone={done} />
      ) : data && !data.dev_login ? (
        <p className="hint">
          Вхід через Telegram ще не налаштовано: адміністратор має вказати бота (<code>DNDSHEET_TELEGRAM_BOT</code> і{" "}
          <code>DNDSHEET_TELEGRAM_BOT_TOKEN</code>).
        </p>
      ) : null}
      {data?.dev_login ? (
        <form
          className="login-dev"
          onSubmit={(event) => {
            event.preventDefault();
            void devLogin();
          }}
        >
          <label>
            <span className="meta">Вхід для розробки (без Telegram) — імʼя гравця</span>
            <input value={name} onChange={(event) => setName(event.target.value)} placeholder="напр. Ігор" />
          </label>
          <button type="submit" className="button" disabled={busy || !name.trim()}>
            Увійти
          </button>
        </form>
      ) : null}
      {error ? <p className="status status--error">{error}</p> : null}
      <p className="hint">
        Без входу доступний <a href="/kb">довідник</a>: види, класи, передісторії, риси, закляття, предмети.
      </p>
    </section>
  );
}

/**
 * Гравець увійшов через id.voronin.app без Telegram (лише Google): персонажі, створені раніше
 * через Telegram, і бот прийдуть, щойно Telegram прив'язано на сторінці акаунта id.
 */
export function LinkTelegramHint({ user }: { user: AuthUser }) {
  const config = useQuery({ queryKey: ["auth-config"], queryFn: fetchAuthConfig, staleTime: Infinity });
  const account = config.data?.login === "id" ? config.data.id_account_url : null;
  if (!account || user.telegram !== false) return null;
  return (
    <p className="hint hint--warn" role="note">
      Привʼяжіть Telegram на{" "}
      <a href={account} target="_blank" rel="noopener noreferrer">
        {account.replace(/^https?:\/\//, "")}
      </a>
      , щоб побачити старих персонажів (створених через вхід Telegram) і отримувати повідомлення від бота. Після
      привʼязки вийдіть і увійдіть знову.
    </p>
  );
}
