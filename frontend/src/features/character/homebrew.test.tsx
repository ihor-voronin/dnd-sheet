import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { override, requests } from "../../test/setup";

import { HomebrewAdd, HomebrewTag } from "./homebrew";

const LIBRARY = {
  status: "ok",
  entries: [
    {
      key: "hb:hb-k3x9q2m7pa@3",
      id: "hb-k3x9q2m7pa",
      version: 3,
      category: "class",
      category_uk: "клас",
      name: "Мандрівник",
      text: "Мандрівник знає дороги.",
      features: [{ name: "Лють предків", level: 3, uses: 2, per: "long" }],
      taken: false,
    },
    {
      key: "hb:hb-ab12cd34ef@1",
      id: "hb-ab12cd34ef",
      version: 1,
      category: "spell",
      category_uk: "закляття",
      name: "Жаринна нитка",
      text: "",
      features: [],
      taken: true,
    },
  ],
};

function renderAdd(categories: string[], onAdd = vi.fn(async () => true)) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <HomebrewAdd characterId="c1" categories={categories} busy={false} onAdd={onAdd} />
    </QueryClientProvider>,
  );
  return { onAdd, user: userEvent.setup() };
}

describe("HomebrewAdd", () => {
  it("loads the library only when opened and adds an entry of this tab", async () => {
    override("GET", "/api/v1/characters/c1/homebrew", { status: 200, body: LIBRARY });
    const { onAdd, user } = renderAdd(["class", "feat"]);
    expect(requests.some((item) => item.url.includes("/homebrew"))).toBe(false);
    await user.click(screen.getByRole("button", { name: "+ Додати з homebrew" }));
    expect(await screen.findByText("Мандрівник")).toBeInTheDocument();
    expect(screen.getByText(/Лють предків: 2 раз\(и\) до тривалого відпочинку, з 3 рівня/)).toBeInTheDocument();
    expect(screen.queryByText("Жаринна нитка")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Додати" }));
    expect(onAdd).toHaveBeenCalledWith("hb:hb-k3x9q2m7pa@3");
    await user.click(screen.getByRole("button", { name: "Сховати" }));
    expect(screen.getByRole("button", { name: "+ Додати з homebrew" })).toBeInTheDocument();
  });

  it("marks what the character already has", async () => {
    override("GET", "/api/v1/characters/c1/homebrew", { status: 200, body: LIBRARY });
    const { user } = renderAdd(["spell"]);
    await user.click(screen.getByRole("button", { name: "+ Додати з homebrew" }));
    expect(await screen.findByText("Уже в персонажа")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Додати" })).not.toBeInTheDocument();
  });

  it.each([
    ["off", /ще не підключено/],
    ["no_id", /увійдіть через id/],
    ["unavailable", /homebrew.voronin.app зараз не відповідає/],
  ])("explains status %s", async (status, text) => {
    override("GET", "/api/v1/characters/c1/homebrew", { status: 200, body: { status, entries: [] } });
    const { user } = renderAdd(["item"]);
    await user.click(screen.getByRole("button", { name: "+ Додати з homebrew" }));
    expect(await screen.findByText(text)).toBeInTheDocument();
  });

  it("points to homebrew when the library has nothing for this tab, and shows a refusal", async () => {
    override("GET", "/api/v1/characters/c1/homebrew", { status: 200, body: LIBRARY });
    const { user } = renderAdd(["item"]);
    await user.click(screen.getByRole("button", { name: "+ Додати з homebrew" }));
    expect(await screen.findByRole("link", { name: /homebrew.voronin.app/ })).toBeInTheDocument();

    const failing = vi.fn(async () => {
      throw new Error("цей запис homebrew уже є в персонажа");
    });
    const second = renderAdd(["class"], failing);
    await second.user.click(screen.getAllByRole("button", { name: "+ Додати з homebrew" })[0]);
    await second.user.click(await screen.findByRole("button", { name: "Додати" }));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("уже є в персонажа"));
  });
});

describe("HomebrewTag", () => {
  it("shows the version of a homebrew copy and nothing otherwise", () => {
    render(
      <>
        <HomebrewTag value="hb:hb-k3x9q2m7pa@3" />
        <HomebrewTag value={null} />
      </>,
    );
    expect(screen.getByText("homebrew · в. 3")).toBeInTheDocument();
    expect(screen.getAllByText(/homebrew/)).toHaveLength(1);
  });
});
