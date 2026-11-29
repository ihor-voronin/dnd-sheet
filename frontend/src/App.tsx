import { TooltipProvider } from "@radix-ui/react-tooltip";
import { QueryClient, QueryClientProvider, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";
import type { MouseEvent, ReactNode } from "react";

import {
  fetchAuthConfig,
  fetchCharacter,
  fetchCharacters,
  fetchMe,
  fetchShared,
  loginTelegramWebApp,
  logout,
} from "./api";
import { LinkTelegramHint, LoginPanel, loginNavigation, signInThroughId } from "./features/auth/Login";
import { BugReport } from "./features/bugs/BugReport";
import { CharacterView } from "./features/character/CharacterView";
import { LevelUpWizard } from "./features/character/LevelUp";
import { CharacterCard } from "./features/home/CharacterCard";
import { Home } from "./features/home/Home";
import { McpGuide } from "./features/mcp/McpGuide";
import { ConnectedApps } from "./features/oauth/ConnectedApps";
import { Consent } from "./features/oauth/Consent";
import { CreateWizard } from "./features/wizard/CreateWizard";
import { isKbSection, kbUrl, openServerPage } from "./seo/kbLinks";
import type { KbSection } from "./seo/kbLinks";
import {
  inTelegram,
  initialHash,
  onTelegramThemeChange,
  paintTelegramChrome,
  startTelegramShell,
  telegram,
  telegramBackButton,
  telegramTheme,
} from "./telegram";

const queryClient = new QueryClient({
  defaultOptions: { queries: { staleTime: 5_000, retry: 1 } },
});

type Route =
  | { name: "home" }
  | { name: "create" }
  | { name: "character"; id: string; tab?: string }
  | { name: "levelup"; id: string }
  | { name: "shared"; token: string }
  | { name: "kb"; section?: KbSection; key?: string }
  | { name: "bugs" }
  | { name: "oauth"; request: string }
  | { name: "mcp" };

/** Сторінки SPA зі справжньою адресою; решта живе в `#/…` (сервер: `SPA_PATHS` в `api/app.py`). */
const PATH_ROUTES: Record<string, Route> = { "/bugs": { name: "bugs" }, "/mcp": { name: "mcp" } };

function parseRoute(): Route {
  const hash = window.location.hash.replace(/^#\/?/, "");
  // Хеш важливіший за шлях: посилання `#/…` усередині застосунку працюють і з /bugs.
  if (!window.location.hash) {
    const byPath = PATH_ROUTES[window.location.pathname.replace(/\/+$/, "")];
    if (byPath) return byPath;
  }
  if (hash === "create") return { name: "create" };
  // Посилання «лише читати»: #/s/<токен> — відкривається без входу.
  if (hash.startsWith("s/")) return { name: "shared", token: decodeURIComponent(hash.slice(2)) };
  if (hash === "bugs") return { name: "bugs" };
  if (hash === "mcp") return { name: "mcp" };
  // Застосунок (MCP) просить доступ: сюди веде сервер авторизації з `/authorize`.
  if (hash.startsWith("oauth/")) return { name: "oauth", request: decodeURIComponent(hash.slice("oauth/".length)) };
  if (hash === "kb" || hash.startsWith("kb/")) {
    const [, section, ...rest] = hash.split("/");
    const key = rest.length ? decodeURIComponent(rest.join("/")) : undefined;
    return { name: "kb", section: isKbSection(section) ? section : undefined, key };
  }
  if (hash.startsWith("character/")) {
    const rest = hash.slice("character/".length);
    if (rest.endsWith("/level-up")) {
      return { name: "levelup", id: decodeURIComponent(rest.slice(0, -"/level-up".length)) };
    }
    // Вкладку листа можна відкрити напряму: після підвищення рівня екран
    // веде одразу до «Заклять», де й обирають нові.
    const [id, query] = rest.split("?");
    const tab = new URLSearchParams(query ?? "").get("tab") ?? undefined;
    return { name: "character", id: decodeURIComponent(id), tab };
  }
  return { name: "home" };
}

/** Адреса маршруту: справжній шлях для /bugs і /mcp, `/#/…` для решти. */
export function routeUrl(next: Route): string {
  if (next.name === "bugs") return "/bugs";
  if (next.name === "mcp") return "/mcp";
  if (next.name === "kb") return kbUrl(next.section, next.key);
  const hash =
    next.name === "home"
      ? "#/"
      : next.name === "oauth"
        ? `#/oauth/${encodeURIComponent(next.request)}`
        : next.name === "create"
          ? "#/create"
          : next.name === "levelup"
            ? `#/character/${encodeURIComponent(next.id)}/level-up`
            : next.name === "shared"
              ? `#/s/${encodeURIComponent(next.token)}`
              : `#/character/${encodeURIComponent(next.id)}${next.tab ? `?tab=${next.tab}` : ""}`;
  return `/${hash}`;
}

function useRoute(): [Route, (next: Route) => void] {
  const [route, setRoute] = useState<Route>(parseRoute);
  useEffect(() => {
    const onChange = () => setRoute(parseRoute());
    window.addEventListener("hashchange", onChange);
    window.addEventListener("popstate", onChange);
    return () => {
      window.removeEventListener("hashchange", onChange);
      window.removeEventListener("popstate", onChange);
    };
  }, []);
  // Довідник — серверні сторінки: старе посилання `#/kb/...` веде на `/kb/...`.
  // Старі `#/bugs` і `#/mcp` — на справжні адреси, без перезавантаження.
  useEffect(() => {
    if (route.name === "kb") {
      openServerPage(routeUrl(route));
      return;
    }
    if (route.name === "bugs" || route.name === "mcp") {
      const url = routeUrl(route);
      if (window.location.pathname !== url) window.history.replaceState(null, "", url);
    } else if (window.location.pathname !== "/" && window.location.hash) {
      // `#/…`-посилання зі сторінки /bugs: шлях лишився б від неї.
      window.history.replaceState(null, "", `/${window.location.hash}`);
    }
  }, [route]);
  // Нова сторінка відкривається згори, а не на висоті, де гравець був на
  // попередній (наприклад, після «Створити персонажа» внизу візарда).
  const page = route.name + ("id" in route ? `:${route.id}` : "") + ("token" in route ? `:${route.token}` : "");
  const shownPage = useRef(page);
  useEffect(() => {
    if (shownPage.current === page) return;
    shownPage.current = page;
    window.scrollTo(0, 0);
  }, [page]);
  const navigate = useCallback((next: Route) => {
    const target = routeUrl(next);
    if (next.name === "kb") {
      openServerPage(target);
      return;
    }
    if (window.location.pathname + window.location.hash !== target) window.history.pushState(null, "", target);
    setRoute(next);
  }, []);
  return [route, navigate];
}

/** Клік по посиланню на сторінку SPA — без перезавантаження; нова вкладка (Ctrl, середня кнопка) — як завжди. */
function inApp(navigate: (next: Route) => void, next: Route) {
  return (event: MouseEvent<HTMLAnchorElement>) => {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    navigate(next);
  };
}

/** Прокрутити до елемента, щойно сторінка його намалює (після переходу між сторінками). */
function scrollToWhenReady(id: string, attempt = 0) {
  window.setTimeout(() => {
    const target = document.getElementById(id);
    if (target) target.scrollIntoView({ block: "start" });
    else if (attempt < 20) scrollToWhenReady(id, attempt + 1);
  }, 60);
}

function CharactersList({ navigate }: { navigate: (next: Route) => void }) {
  const { data, isPending, error } = useQuery({
    queryKey: ["characters"],
    queryFn: fetchCharacters,
  });

  // Лічильник — лише ближче до межі: гравцю з трьома героями «3 з 50» нічого не каже.
  const limit = data?.limit ?? 0;
  const full = Boolean(data && limit && data.total >= limit);
  const nearLimit = Boolean(data && limit && data.total >= limit * 0.8);

  return (
    <section className="saved" id="my-characters">
      <div className="saved-head">
        <h2>
          Мої персонажі
          {nearLimit ? (
            <span className={`saved-count ${full ? "saved-count--full" : ""}`}>
              {data!.total} з {limit}
            </span>
          ) : null}
        </h2>
        <button
          type="button"
          className="button button--primary"
          disabled={full}
          title={full ? "Досягнуто межі персонажів" : undefined}
          onClick={() => navigate({ name: "create" })}
        >
          Створити персонажа
        </button>
      </div>
      {isPending ? <p className="status">Читаємо збережених…</p> : null}
      {error ? (
        <p className="status status--error">
          Не вдалося прочитати список: {error instanceof Error ? error.message : String(error)}
        </p>
      ) : null}
      {data?.draft_id && full ? (
        <p className="hint">Є незавершене створення персонажа — завершити його можна, коли звільниться місце.</p>
      ) : null}
      {data?.draft_id && !full ? (
        <p className="hint">
          Є незавершене створення персонажа.{" "}
          <button
            type="button"
            className="link-button"
            onClick={() => {
              // Чернетка в базі: продовжити можна з будь-якого пристрою.
              try {
                window.localStorage.setItem("dndsheet.draft", data.draft_id!);
              } catch {
                // приватний режим — візард почне нову чернетку
              }
              navigate({ name: "create" });
            }}
          >
            Продовжити
          </button>
        </p>
      ) : null}
      {full ? (
        <p className="hint hint--warn">
          Це межа: {limit} персонажів. Щоб створити нового, відкрийте того, кого вже не граєте, і видаліть його внизу
          листа.
        </p>
      ) : null}
      {data && data.total === 0 ? (
        <p className="hint">
          Поки що нікого немає. Візард збере чернетку на кожному кроці — навіть якщо закрити вкладку.
        </p>
      ) : null}
      {data && data.total > 0 ? (
        <ul className="roster">
          {data.items.map((item) => (
            <li key={item.id}>
              <CharacterCard entry={item} />
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}

function CharacterPage({ id, tab, navigate }: { id: string; tab?: string; navigate: (next: Route) => void }) {
  const queryClient = useQueryClient();
  const { data, isPending, error } = useQuery({
    queryKey: ["character", id],
    queryFn: () => fetchCharacter(id),
  });

  if (isPending) return <p className="status">Читаємо персонажа…</p>;
  if (error) {
    return (
      <p className="status status--error">
        Не вдалося прочитати персонажа: {error instanceof Error ? error.message : String(error)}
      </p>
    );
  }
  return (
    <>
      <p className="crumbs">
        <button type="button" className="link-button" onClick={() => navigate({ name: "home" })}>
          ← до списку
        </button>
      </p>
      {/* key: інший персонаж — новий лист, а не стан попереднього (версії різних листів не порівнюються). */}
      <CharacterView
        key={id}
        initial={data.sheet}
        initialTab={tab}
        onDeleted={() => {
          queryClient.removeQueries({ queryKey: ["character", id] });
          void queryClient.invalidateQueries({ queryKey: ["characters"] });
          navigate({ name: "home" });
        }}
      />
    </>
  );
}

/** Лист за посиланням: той самий вигляд, але без жодних змін; друк і PDF — за посиланням. */
function SharedPage({ token }: { token: string }) {
  const { data, isPending, error } = useQuery({
    queryKey: ["shared", token],
    queryFn: () => fetchShared(token),
    retry: false,
  });
  if (isPending) return <p className="status">Відкриваємо лист…</p>;
  if (error || !data) {
    return (
      <p className="status status--error">Посилання недійсне або власник його вимкнув. Попросіть нове посилання.</p>
    );
  }
  return <CharacterView key={token} initial={data.sheet} shareToken={token} />;
}

function LevelUpPage({ id, navigate }: { id: string; navigate: (next: Route) => void }) {
  const queryClient = useQueryClient();

  return (
    <>
      <p className="crumbs">
        <button type="button" className="link-button" onClick={() => navigate({ name: "character", id })}>
          ← до листа
        </button>
      </p>
      <LevelUpWizard
        characterId={id}
        onCancel={() => navigate({ name: "character", id })}
        onOpenSpells={() => navigate({ name: "character", id, tab: "spells" })}
        onDone={() => {
          // Лист уже змінився на сервері: стара відповідь у кеші недійсна.
          void queryClient.invalidateQueries({ queryKey: ["character", id] });
          void queryClient.invalidateQueries({ queryKey: ["level-up", id] });
          void queryClient.invalidateQueries({ queryKey: ["characters"] });
          window.location.hash = `#/character/${encodeURIComponent(id)}`;
        }}
      />
    </>
  );
}

const THEME_KEY = "dndsheet.theme";

/** Темна тема — типова; світлу гравець вмикає сам, вибір памʼятає браузер.
 *  У Telegram тема — як у самого Telegram (і змінюється разом із ним). */
function useTheme(): ["night" | "day", () => void] {
  const [theme, setTheme] = useState<"night" | "day">(() => {
    const fromTelegram = telegramTheme();
    if (fromTelegram) return fromTelegram;
    try {
      return window.localStorage.getItem(THEME_KEY) === "day" ? "day" : "night";
    } catch {
      return "night";
    }
  });
  useEffect(() => {
    onTelegramThemeChange(() => setTheme(telegramTheme() ?? "night"));
  }, []);
  useEffect(() => {
    if (theme === "day") document.documentElement.dataset.theme = "day";
    else delete document.documentElement.dataset.theme;
    paintTelegramChrome();
    if (inTelegram) return;
    try {
      window.localStorage.setItem(THEME_KEY, theme);
    } catch {
      // приватний режим — тема просто не запамʼятається
    }
  }, [theme]);
  return [theme, () => setTheme((current) => (current === "day" ? "night" : "day"))];
}

/** Хто зайшов: `undefined` — ще питаємо, `null` — гість. */
function useCurrentUser() {
  const me = useQuery({ queryKey: ["me"], queryFn: fetchMe, staleTime: 60_000 });
  return me.isPending ? undefined : (me.data?.user ?? null);
}

function UserBar({ navigate }: { navigate: (next: Route) => void }) {
  const queryClient = useQueryClient();
  const user = useCurrentUser();
  const config = useQuery({ queryKey: ["auth-config"], queryFn: fetchAuthConfig, staleTime: Infinity });
  if (user === undefined) return null;
  if (!user) {
    // Вхід через id: одразу на id.voronin.app, як і кнопка в панелі входу; інакше — на головну до віджета.
    return (
      <button
        type="button"
        className="link-button"
        onClick={() => (config.data?.login === "id" ? signInThroughId() : navigate({ name: "home" }))}
      >
        Увійти
      </button>
    );
  }
  // Вхід через id: імʼя веде на сторінку акаунта id.voronin.app — способи входу, обʼєднання акаунтів.
  const account = config.data?.login === "id" ? config.data.id_account_url : null;
  return (
    <span className="userbar">
      {account ? (
        <a className="meta userbar__account" href={account} title="Ваш акаунт на id.voronin.app: способи входу">
          {user.name}
        </a>
      ) : (
        <span className="meta">{user.name}</span>
      )}
      {config.data?.auth_enabled && !inTelegram ? (
        <button
          type="button"
          className="link-button"
          onClick={() => {
            void logout()
              .then(
                (result) => result.end_session ?? null,
                () => null,
              )
              .then((endSession) => {
                try {
                  window.localStorage.removeItem("dndsheet.draft");
                } catch {
                  // нічого
                }
                queryClient.clear();
                // Вхід через id: вийти й з id.voronin.app, інакше «Увійти» мовчки впустить того самого.
                if (endSession) loginNavigation.go(endSession);
                else navigate({ name: "home" });
              });
          }}
        >
          Вийти
        </button>
      ) : null}
    </span>
  );
}

/** Назва вкладки для кожної сторінки (лист персонажа ставить своє імʼя сам, у CharacterView). */
const SITE_TITLE = "Лист персонажа D&D 5e українською — створення й довідник";
const PAGE_TITLES: Partial<Record<Route["name"], string>> = {
  kb: "Довідник D&D 5e українською — види, класи, закляття, предмети",
  create: "Створення персонажа D&D 5e — покроково за правилами 2014",
  levelup: "Підвищення рівня — лист персонажа D&D 5e",
  mcp: "ІІ-асистент (MCP) для листа персонажа D&D 5e",
  bugs: "Знайшли помилку? — лист персонажа D&D 5e",
  oauth: "Підключення застосунку — лист персонажа D&D 5e",
};

export function pageTitle(route: Route): string {
  return PAGE_TITLES[route.name] ?? SITE_TITLE;
}

function Shell() {
  const [route, navigate] = useRoute();
  const [theme, toggleTheme] = useTheme();
  const user = useCurrentUser();
  const authConfig = useQuery({ queryKey: ["auth-config"], queryFn: fetchAuthConfig, staleTime: Infinity });
  const needsUser = route.name === "create" || route.name === "character" || route.name === "levelup";

  useEffect(() => {
    if (route.name !== "character" && route.name !== "shared") document.title = pageTitle(route);
  }, [route]);

  // Telegram: його кнопка «Назад» — усюди, крім головної.
  useEffect(
    () =>
      telegramBackButton(route.name !== "home", () => {
        if (window.history.length > 1) window.history.back();
        else navigate({ name: "home" });
      }),
    [route.name, navigate],
  );

  // Лист персонажа має темну «дошку» на всю ширину; решта застосунку світла.
  // Клас ставимо і на <html>, інакше за межами body видно світлий canvas.
  useEffect(() => {
    const board = route.name === "character" || route.name === "shared";
    document.body.classList.toggle("board", board);
    document.documentElement.classList.toggle("board", board);
    // Нічна сесія = ті самі токени theme.css, лише інші значення.
    return () => {
      document.body.classList.remove("board");
      document.documentElement.classList.remove("board");
    };
  }, [route.name]);

  return (
    <main className={route.name === "character" || route.name === "shared" ? "app app--board" : "app"}>
      <div className="topbar">
        <a className="badge badge--home" href="/#/" title="На головну">
          <img className="topbar__mark" src="/favicon.svg" alt="" width={20} height={20} />
          Книга гравця 2014 ·{" "}
          {route.name === "create"
            ? "створення персонажа"
            : route.name === "levelup"
              ? "підвищення рівня"
              : route.name === "shared"
                ? "лист персонажа · перегляд"
                : route.name === "home"
                  ? "головна"
                  : route.name === "bugs"
                    ? "знайшли помилку"
                    : route.name === "oauth"
                      ? "підключення застосунку"
                      : route.name === "mcp"
                        ? "ІІ-асистент"
                        : "лист персонажа"}
        </a>
        <nav className="topnav" aria-label="Розділи">
          <button
            type="button"
            className="link-button"
            aria-current={route.name === "home" ? "page" : undefined}
            onClick={() => {
              navigate({ name: "home" });
              // «Мої персонажі» — це список, а не верх головної: на телефоні він
              // під обкладинкою й прикладами листа, тож ведемо одразу до нього.
              if (user) scrollToWhenReady("my-characters");
            }}
          >
            {user ? "Мої персонажі" : "Головна"}
          </button>
          <a className="link-button" href="/kb">
            Довідник
          </a>
          <UserBar navigate={navigate} />
          {inTelegram ? null : (
            <button type="button" className="link-button theme-toggle" onClick={toggleTheme}>
              {theme === "day" ? "Темна тема" : "Світла тема"}
            </button>
          )}
        </nav>
      </div>
      {user === undefined && route.name !== "kb" && route.name !== "oauth" && route.name !== "mcp" ? (
        <p className="status">Перевіряємо вхід…</p>
      ) : null}
      {user === null && needsUser ? (
        <LoginPanel
          reason={
            needsUser
              ? "Створювати й відкривати персонажів можна після входу через Telegram. Довідник доступний і без входу."
              : undefined
          }
          idReason="Створювати й відкривати персонажів можна після входу. Довідник доступний і без входу."
        />
      ) : null}
      {route.name === "home" ? (
        <Home
          onOpenMcp={() => navigate({ name: "mcp" })}
          account={
            user === undefined ? null : user ? (
              <>
                <LinkTelegramHint user={user} />
                <CharactersList navigate={navigate} />
                <ConnectedApps />
              </>
            ) : (
              <div id="login">
                <LoginPanel />
              </div>
            )
          }
          actions={
            <>
              {user ? (
                <button type="button" className="button button--primary" onClick={() => navigate({ name: "create" })}>
                  Створити персонажа
                </button>
              ) : (
                <button
                  type="button"
                  className="button button--primary"
                  onClick={() =>
                    authConfig.data?.login === "id"
                      ? signInThroughId("/#/create")
                      : document.getElementById("login")?.scrollIntoView({ behavior: "smooth", block: "start" })
                  }
                >
                  Увійти й створити персонажа
                </button>
              )}
              <a className="button" href="/kb">
                Відкрити довідник
              </a>
            </>
          }
        />
      ) : null}
      {user && route.name === "create" ? (
        <CreateWizard onFinished={(characterId) => navigate({ name: "character", id: characterId })} />
      ) : null}
      {user && route.name === "character" ? <CharacterPage id={route.id} tab={route.tab} navigate={navigate} /> : null}
      {user && route.name === "levelup" ? <LevelUpPage id={route.id} navigate={navigate} /> : null}
      {route.name === "shared" ? <SharedPage token={route.token} /> : null}
      {route.name === "bugs" ? <BugReport /> : null}
      {route.name === "oauth" ? <Consent requestId={route.request} /> : null}
      {route.name === "mcp" ? <McpGuide signedIn={Boolean(user)} /> : null}
      <footer className="site-footer">
        <a href="/bugs" className="site-footer__bug" onClick={inApp(navigate, { name: "bugs" })}>
          Знайшли помилку?
        </a>{" "}
        ·{" "}
        <a href="/mcp" onClick={inApp(navigate, { name: "mcp" })}>
          ІІ-асистент (MCP)
        </a>
        <span className="site-footer__note">
          {" "}
          · неофіційний некомерційний фанатський проєкт ·{" "}
          <a href="https://github.com/ihor-voronin/dnd-sheet" target="_blank" rel="noopener noreferrer">
            код на GitHub
          </a>
        </span>
        {/* Сім'я брендів voronin.app; стане посиланням, коли запрацює головна voronin.app. */}
        <span className="site-footer__family">
          <img src="/voronin-app.svg" alt="" width={16} height={16} />
          частина voronin.app
        </span>
      </footer>
    </main>
  );
}

/**
 * Mini App: до показу застосунку — вхід за `initData` від Telegram (гравцю не
 * треба нічого натискати). Невдалий вхід не ховає довідник: застосунок
 * відкривається як для гостя, з поясненням угорі.
 */
function TelegramGate({ children }: { children: ReactNode }) {
  const client = useQueryClient();
  const started = useRef(false);
  const [state, setState] = useState<"pending" | "ready" | { error: string }>(inTelegram ? "pending" : "ready");

  useEffect(() => {
    if (!telegram || started.current) return;
    started.current = true;
    startTelegramShell();
    const hash = initialHash();
    if (hash) window.history.replaceState(null, "", hash);
    loginTelegramWebApp(telegram.initData)
      .then(() => {
        void client.invalidateQueries({ queryKey: ["me"] });
        setState("ready");
      })
      .catch((failure: unknown) => setState({ error: failure instanceof Error ? failure.message : String(failure) }));
  }, [client]);

  if (state === "pending") return <p className="status telegram-status">Входимо через Telegram…</p>;
  return (
    <>
      {typeof state === "object" ? (
        <p className="status status--error telegram-status" role="alert">
          Не вдалося увійти через Telegram: {state.error}. Довідник доступний і так.
        </p>
      ) : null}
      {children}
    </>
  );
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <TooltipProvider>
        <TelegramGate>
          <Shell />
        </TelegramGate>
      </TooltipProvider>
    </QueryClientProvider>
  );
}
