import { screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { renderApp } from "../../test/render";
import { override, requests } from "../../test/setup";

/** The form's submit button (the top bar has its own «Увійти» link-button). */
function submitButton(): HTMLElement {
  return screen.getAllByRole("button", { name: "Увійти" }).find((button) => button.getAttribute("type") === "submit")!;
}

const GUEST = { status: 200, body: { user: null } };

function config(fields: Record<string, unknown>) {
  return {
    status: 200,
    body: { auth_enabled: true, telegram_bot: null, telegram_ready: false, dev_login: false, ...fields },
  };
}

describe("sign-in panel", () => {
  it("loads the Telegram widget and signs in through it", async () => {
    override("GET", "/api/v1/auth/me", GUEST);
    override("GET", "/api/v1/auth/config", config({ telegram_bot: "dnd_bot", telegram_ready: true }));
    override("POST", "/api/v1/auth/telegram", { status: 200, body: { user: { id: "1", name: "Т" } } });
    await renderApp("#/");
    await waitFor(() => expect(document.querySelector("script[data-telegram-login='dnd_bot']")).not.toBeNull());
    // Новий гравець дозволяє ботові писати: інакше вітання від бота не дійде.
    const widget = document.querySelector("script[data-telegram-login='dnd_bot']");
    expect(widget?.getAttribute("data-request-access")).toBe("write");
    window.onTelegramAuth?.({ id: 1, hash: "x" });
    await waitFor(() => expect(requests.some((item) => item.url === "/api/v1/auth/telegram")).toBe(true));
  });

  it("shows why a Telegram sign-in failed", async () => {
    override("GET", "/api/v1/auth/me", GUEST);
    override("GET", "/api/v1/auth/config", config({ telegram_bot: "dnd_bot", telegram_ready: true }));
    override("POST", "/api/v1/auth/telegram", { status: 401, body: { detail: "Застарілий підпис" } });
    await renderApp("#/");
    await waitFor(() => expect(window.onTelegramAuth).toBeTypeOf("function"));
    window.onTelegramAuth?.({ id: 1 });
    expect(await screen.findByText("Застарілий підпис")).toBeInTheDocument();
  });

  it("says when Telegram isn't configured", async () => {
    override("GET", "/api/v1/auth/me", GUEST);
    override("GET", "/api/v1/auth/config", config({}));
    await renderApp("#/");
    expect(await screen.findByText(/ще не налаштовано/)).toBeInTheDocument();
  });

  it("signs in by name in development", async () => {
    override("GET", "/api/v1/auth/me", GUEST);
    override("GET", "/api/v1/auth/config", config({ dev_login: true }));
    override("POST", "/api/v1/auth/dev", { status: 200, body: { user: { id: "1", name: "Ігор" } } });
    const { user } = await renderApp("#/");
    await user.type(await screen.findByPlaceholderText("напр. Ігор"), "Ігор");
    await user.click(submitButton());
    await waitFor(() =>
      expect(requests.find((item) => item.url === "/api/v1/auth/dev")?.body).toEqual({ name: "Ігор" }),
    );
  });

  it("shows a refused development sign-in", async () => {
    override("GET", "/api/v1/auth/me", GUEST);
    override("GET", "/api/v1/auth/config", config({ dev_login: true }));
    override("POST", "/api/v1/auth/dev", { status: 403, body: { detail: "Вимкнено" } });
    const { user } = await renderApp("#/");
    await user.type(await screen.findByPlaceholderText("напр. Ігор"), "X");
    await user.click(submitButton());
    expect(await screen.findByText("Вимкнено")).toBeInTheDocument();
  });
});

describe("sign-in through id.voronin.app", () => {
  const ID_CONFIG = config({
    telegram_bot: "dnd_bot",
    telegram_ready: true,
    login: "id",
    id_account_url: "https://id.voronin.app/account",
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("shows one id button instead of the Telegram widget and goes to the server's login", async () => {
    override("GET", "/api/v1/auth/me", GUEST);
    override("GET", "/api/v1/auth/config", ID_CONFIG);
    const { user } = await renderApp("#/");
    const button = await screen.findByRole("button", { name: "Увійти через id.voronin.app" });
    expect(document.querySelector("script[data-telegram-login]")).toBeNull();
    const { loginNavigation } = await import("./Login");
    const go = vi.spyOn(loginNavigation, "go").mockImplementation(() => undefined);
    await user.click(button);
    expect(go).toHaveBeenCalledWith("/api/v1/auth/login?next=%2F%23%2F");
    // Одна малинова заливка на екран: основна кнопка — у hero, кнопка в панелі «Вхід» — без заливки.
    expect(button).not.toHaveClass("button--primary");
    expect(document.querySelectorAll(".button--primary")).toHaveLength(1);
  });

  it("sends every «Увійти» straight to id: the top bar back to this page, the home button to the wizard", async () => {
    override("GET", "/api/v1/auth/me", GUEST);
    override("GET", "/api/v1/auth/config", ID_CONFIG);
    const { user } = await renderApp("#/kb");
    const { loginNavigation } = await import("./Login");
    const go = vi.spyOn(loginNavigation, "go").mockImplementation(() => undefined);
    await user.click(await screen.findByRole("button", { name: "Увійти" }));
    expect(go).toHaveBeenLastCalledWith("/api/v1/auth/login?next=%2F%23%2Fkb");

    window.location.hash = "#/";
    await user.click(await screen.findByRole("button", { name: "Увійти й створити персонажа" }));
    expect(go).toHaveBeenLastCalledWith("/api/v1/auth/login?next=%2F%23%2Fcreate");
  });

  it("keeps the old top-bar and home buttons while the server says telegram", async () => {
    override("GET", "/api/v1/auth/me", GUEST);
    override("GET", "/api/v1/auth/config", config({ dev_login: true, login: "telegram" }));
    const { user } = await renderApp("#/kb");
    const { loginNavigation } = await import("./Login");
    const go = vi.spyOn(loginNavigation, "go").mockImplementation(() => undefined);
    const top = (await screen.findAllByRole("button", { name: "Увійти" })).find(
      (button) => button.getAttribute("type") === "button",
    )!;
    await user.click(top);
    await waitFor(() => expect(window.location.hash).toBe("#/"));
    await user.click(await screen.findByRole("button", { name: "Увійти й створити персонажа" }));
    expect(go).not.toHaveBeenCalled();
  });

  it("keeps the Telegram widget while the server says telegram", async () => {
    override("GET", "/api/v1/auth/me", GUEST);
    override(
      "GET",
      "/api/v1/auth/config",
      config({ telegram_bot: "dnd_bot", telegram_ready: true, login: "telegram" }),
    );
    await renderApp("#/");
    await waitFor(() => expect(document.querySelector("script[data-telegram-login='dnd_bot']")).not.toBeNull());
    expect(screen.queryByRole("button", { name: "Увійти через id.voronin.app" })).not.toBeInTheDocument();
  });

  it("says why the sign-in came back and drops the reason from the address", async () => {
    override("GET", "/api/v1/auth/me", GUEST);
    override("GET", "/api/v1/auth/config", ID_CONFIG);
    await renderApp("/?login_error=cancelled#/");
    expect(await screen.findByText("Вхід скасовано.")).toBeInTheDocument();
    expect(window.location.search).toBe("");
    expect(window.location.hash).toBe("#/");
  });

  it("asks a player without Telegram to link it on the id account page", async () => {
    override("GET", "/api/v1/auth/me", {
      status: 200,
      body: { user: { id: "u1", name: "Ігор", username: null, photo_url: null, telegram: false } },
    });
    override("GET", "/api/v1/auth/config", ID_CONFIG);
    override("GET", "/api/v1/characters", { status: 200, body: { items: [] } });
    await renderApp("#/");
    const link = await screen.findByRole("link", { name: "id.voronin.app/account" });
    expect(link).toHaveAttribute("href", "https://id.voronin.app/account");
    expect(screen.getByRole("note")).toHaveTextContent("Привʼяжіть Telegram");
  });

  it("doesn't nag a player who has Telegram", async () => {
    override("GET", "/api/v1/auth/me", {
      status: 200,
      body: { user: { id: "u1", name: "Ігор", username: null, photo_url: null, telegram: true } },
    });
    override("GET", "/api/v1/auth/config", ID_CONFIG);
    override("GET", "/api/v1/characters", { status: 200, body: { items: [] } });
    await renderApp("#/");
    expect(await screen.findByRole("button", { name: "Вийти" })).toBeInTheDocument();
    expect(screen.queryByRole("note")).not.toBeInTheDocument();
    // Імʼя вгорі — посилання на сторінку акаунта id (способи входу, обʼєднання).
    expect(screen.getByRole("link", { name: "Ігор" })).toHaveAttribute("href", "https://id.voronin.app/account");
  });

  it("shows the name as plain text while the server says telegram", async () => {
    override("GET", "/api/v1/auth/me", {
      status: 200,
      body: { user: { id: "u1", name: "Ігор", username: null, photo_url: null, telegram: true } },
    });
    override("GET", "/api/v1/auth/config", config({ login: "telegram" }));
    override("GET", "/api/v1/characters", { status: 200, body: { items: [] } });
    await renderApp("#/");
    expect(await screen.findByRole("button", { name: "Вийти" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Ігор" })).not.toBeInTheDocument();
  });

  it("signs out of id.voronin.app too", async () => {
    override("GET", "/api/v1/auth/me", {
      status: 200,
      body: { user: { id: "u1", name: "Ігор", username: null, photo_url: null, telegram: true } },
    });
    override("GET", "/api/v1/auth/config", ID_CONFIG);
    override("GET", "/api/v1/characters", { status: 200, body: { items: [] } });
    override("POST", "/api/v1/auth/logout", {
      status: 200,
      body: { user: null, end_session: "https://id.voronin.app/oidc/v1/end_session?client_id=c" },
    });
    const { user } = await renderApp("#/");
    const { loginNavigation } = await import("./Login");
    const go = vi.spyOn(loginNavigation, "go").mockImplementation(() => undefined);
    await user.click(await screen.findByRole("button", { name: "Вийти" }));
    await waitFor(() => expect(go).toHaveBeenCalledWith("https://id.voronin.app/oidc/v1/end_session?client_id=c"));
  });
});
