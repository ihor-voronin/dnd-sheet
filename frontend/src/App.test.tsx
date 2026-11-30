import { screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { renderApp } from "./test/render";
import { override, requests } from "./test/setup";
import { ids } from "./test/tape";

describe("App shell", () => {
  it("shows the home page with the player's characters", async () => {
    const { user } = await renderApp("#/");
    expect(await screen.findByRole("heading", { name: "Мої персонажі" })).toBeInTheDocument();
    await screen.findAllByRole("link", { name: /рівень|рівня/i });
    await user.click(screen.getByRole("button", { name: "Мої персонажі" }));
    expect(screen.queryByRole("button", { name: /Світла тема/ })).not.toBeInTheDocument();
  });

  it("asks a guest to sign in before opening a character", async () => {
    override("GET", "/api/v1/auth/me", { status: 200, body: { user: null } });
    await renderApp(`#/character/${ids["fighter-1"]}`);
    expect(await screen.findByText(/після входу через Telegram/)).toBeInTheDocument();
  });

  it("shows the guest home page with a login panel", async () => {
    override("GET", "/api/v1/auth/me", { status: 200, body: { user: null } });
    const { user } = await renderApp("#/");
    const enter = await screen.findByRole("button", { name: "Увійти й створити персонажа" });
    await user.click(enter);
    await user.click(screen.getByRole("button", { name: "Головна" }));
  });

  it("opens a character sheet and goes back to the list", async () => {
    const { user } = await renderApp(`#/character/${ids["fighter-1"]}`);
    await user.click(await screen.findByRole("button", { name: "← до списку" }));
    await waitFor(() => expect(window.location.hash).toBe("#/"));
  });

  it("shows the family 404 for a missing character", async () => {
    override("GET", "/api/v1/characters/nobody", { status: 404, body: { detail: "Персонажа немає" } });
    const { user } = await renderApp("#/character/nobody");
    expect(await screen.findByRole("heading", { name: "Цієї сторінки немає в книзі" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "На головну" }));
    await waitFor(() => expect(window.location.hash).toBe("#/"));
  });

  it("shows the family 404 for an unknown route and keeps Telegram launch params at home", async () => {
    const { user } = await renderApp("#/no-such-page");
    expect(await screen.findByRole("heading", { name: "Цієї сторінки немає в книзі" })).toBeInTheDocument();
    expect(document.title).toBe("Цієї сторінки немає в книзі · dnd.voronin.app");
    await user.click(screen.getByRole("button", { name: "На головну" }));
    await waitFor(() => expect(window.location.hash).toBe("#/"));
  });

  it("retries the list of characters in place after a failed load", async () => {
    let down = true;
    override("GET", "/api/v1/characters", () =>
      down ? { status: 500, body: { detail: "База спить" } } : { status: 200, body: { items: [] } },
    );
    const { user } = await renderApp("#/");
    expect(
      await screen.findByText(/Не вдалося прочитати список\. База спить/, undefined, { timeout: 4000 }),
    ).toBeInTheDocument();
    down = false;
    await user.click(screen.getByRole("button", { name: "Спробувати ще раз" }));
    await waitFor(() => expect(screen.queryByText(/Не вдалося прочитати список/)).not.toBeInTheDocument());
  });

  it("keeps Telegram launch params (#tgWebAppData=…) at home, not 404", async () => {
    await renderApp("#tgWebAppData=x&tgWebAppVersion=8.0");
    expect(await screen.findByRole("heading", { name: /Лист персонажа D&D/ })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Цієї сторінки немає в книзі" })).not.toBeInTheDocument();
  });

  it("explains a failed load during a deploy and retries in place", async () => {
    let down = true;
    override("GET", "/api/v1/characters/flaky", () =>
      down ? { status: 503, body: "<html>оновлюється</html>" } : { status: 404, body: { detail: "немає" } },
    );
    const { user } = await renderApp("#/character/flaky");
    expect(
      await screen.findByText(/Не вдалося прочитати персонажа\. Сайт саме оновлюється/, undefined, { timeout: 4000 }),
    ).toBeInTheDocument();
    down = false;
    await user.click(screen.getByRole("button", { name: "Спробувати ще раз" }));
    expect(await screen.findByRole("heading", { name: "Цієї сторінки немає в книзі" })).toBeInTheDocument();
  });

  it("opens a shared sheet without signing in", async () => {
    override("GET", "/api/v1/auth/me", { status: 200, body: { user: null } });
    await renderApp("#/s/some-token");
    await waitFor(() => expect(requests.some((item) => item.url.startsWith("/api/v1/shared/some-token"))).toBe(true));
  });

  it("says when a shared link is revoked", async () => {
    override("GET", "/api/v1/shared/", { status: 404, body: { detail: "немає" } });
    await renderApp("#/s/dead");
    expect(await screen.findByText(/Посилання недійсне/)).toBeInTheDocument();
  });

  it("shows the bug report page", async () => {
    await renderApp("#/bugs");
    expect(await screen.findAllByText(/github\.com|GitHub/)).not.toHaveLength(0);
  });

  it("opens the bug report and the assistant page at real addresses", async () => {
    const { user } = await renderApp("/bugs");
    expect(await screen.findByRole("heading", { name: "Знайшли помилку?" })).toBeInTheDocument();
    await user.click(screen.getByRole("link", { name: "ІІ-асистент (MCP)" }));
    await waitFor(() => expect(window.location.pathname).toBe("/mcp"));
  });

  it("moves old #/bugs links to the real address", async () => {
    await renderApp("#/mcp");
    await waitFor(() => expect(window.location.pathname).toBe("/mcp"));
    expect(window.location.hash).toBe("");
  });

  it("drops the page path when an in-app #/ link is followed", async () => {
    await renderApp("/bugs");
    window.location.hash = "#/create";
    await waitFor(() => expect(window.location.pathname).toBe("/"));
    expect(window.location.hash).toBe("#/create");
  });

  it("sends old compendium links to the server pages", async () => {
    await renderApp("#/kb/spells/phb-2014%2Fspell%2Ffireball");
    const links = await import("./seo/kbLinks");
    await waitFor(() => expect(links.openServerPage).toHaveBeenCalledWith("/kb/spells/fireball"));
  });

  it("links the compendium as real pages from the home page", async () => {
    override("GET", "/api/v1/auth/me", { status: 200, body: { user: null } });
    await renderApp("#/");
    expect(await screen.findByRole("link", { name: "Відкрити довідник" })).toHaveAttribute("href", "/kb");
    expect(screen.getByRole("link", { name: "Довідник" })).toHaveAttribute("href", "/kb");
    const spells = await screen.findByRole("link", { name: /Закляття/ });
    expect(spells).toHaveAttribute("href", "/kb/spells");
  });

  it("signs out", async () => {
    override("GET", "/api/v1/auth/config", {
      status: 200,
      body: { auth_enabled: true, telegram_bot: "bot", telegram_ready: true, dev_login: false },
    });
    override("POST", "/api/v1/auth/logout", { status: 200, body: { user: null } });
    const { user } = await renderApp("#/");
    await user.click(await screen.findByRole("button", { name: "Вийти" }));
    await waitFor(() => expect(requests.some((item) => item.url === "/api/v1/auth/logout")).toBe(true));
  });

  it("continues an unfinished draft from the list", async () => {
    const { user } = await renderApp("#/");
    const resume = await screen.findByRole("button", { name: "Продовжити" });
    await user.click(resume);
    await waitFor(() => expect(window.location.hash).toBe("#/create"));
  });
});
