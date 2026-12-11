import { screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { explore } from "../../test/explore";
import { renderApp } from "../../test/render";
import { override, requests } from "../../test/setup";
import { ids, lookup } from "../../test/tape";

const CHARACTERS = [
  "fighter-1",
  "warlock-1",
  "fighter-2-wizard-3",
  "wizard-4",
  "warlock-5",
  "cleric-5",
  "multiclass-14",
];

async function openLevelUp(key: string) {
  const app = await renderApp(`#/character/${ids[key]}/level-up`);
  await waitFor(() => expect(requests.some((item) => item.url.endsWith("/level-up"))).toBe(true));
  await screen.findAllByRole("button", { name: /до листа/ });
  return app;
}

/** План «чаклун 1 → 2» з новими викликами — як їх дає сервер (група, описи, передумови). */
function warlockPlanWithInvocations() {
  const url = `/api/v1/characters/${ids["warlock-1"]}/level-up`;
  const body = structuredClone(lookup("GET", url, undefined)!.body) as {
    plans: { class_key: string; class_choices?: unknown[] }[];
  };
  const option = (name_en: string, name_uk: string, text_uk: string, locked: string | null = null) => ({
    name_en,
    name_uk,
    text_en: "lorem",
    text_uk,
    prerequisite: locked ? "Level 9 Warlock" : null,
    locked,
  });
  body.plans.find((plan) => plan.class_key === "warlock")!.class_choices = [
    {
      key: "warlock:Eldritch Invocations",
      class_key: "warlock",
      group: "Eldritch Invocations",
      group_uk: "Містичні виклики",
      origin: null,
      slots: 2,
      open_ended: false,
      chosen: [],
      options: [
        option("Armor of Shadows", "Броня тіней", "Ви можете чарувати обладунок мага на себе."),
        option("Ascendant Step", "Піднесений крок", "Левітація на себе.", "потрібен 9 рівень"),
        option("Beguiling Influence", "Чари впливу", "Ви отримуєте володіння навичками Обман і Переконання."),
      ],
    },
  ];
  override("GET", `${url}$`, { status: 200, body });
  override("POST", `${url}$`, { status: 422, body: { detail: "перевірка" } });
  return url;
}

describe("level up", () => {
  it.each(CHARACTERS)("plans the next level of %s", async (key) => {
    const { user } = await openLevelUp(key);
    await explore(user, document.querySelector("main") as HTMLElement, { rounds: 4, maxClicks: 200 });
    expect(document.querySelector("main")).toBeInTheDocument();
  });

  it("applies a level and reports what it gave", async () => {
    const { user } = await openLevelUp("fighter-1");
    // Step 1 is the class: the plan (and the apply button) shows up after it.
    await user.click(screen.getByRole("button", { name: /Воїн \(Fighter\) 1 → 2/ }));
    await waitFor(() => expect(document.querySelector(".button--seal")).not.toBeNull());
    await user.click(document.querySelector<HTMLButtonElement>(".button--seal")!);
    await waitFor(() =>
      expect(requests.some((item) => item.method === "POST" && item.url.endsWith("/level-up"))).toBe(true),
    );
    await explore(user, document.querySelector("main") as HTMLElement, { rounds: 2 });
  });

  it("levels a cleric and prepares the day's spells right away", async () => {
    const { user } = await openLevelUp("cleric-5");
    await user.click(screen.getByRole("button", { name: /Жрець \(Cleric\) 5 → 6/ }));
    await waitFor(() => expect(document.querySelector(".button--seal")).not.toBeNull());
    // An ability score improvement level asks for +2 / +1+1 / a feat first.
    for (const mode of screen.queryAllByRole("button", { name: /\+2|\+1 і \+1|риса/i })) await user.click(mode);
    for (const select of screen.queryAllByRole("combobox") as HTMLSelectElement[]) {
      if (select.options.length > 1) await user.selectOptions(select, select.options[1].value);
    }
    const twoMode = screen.queryAllByRole("button", { name: /^\+2/ })[0];
    if (twoMode) await user.click(twoMode);
    const seal = document.querySelector<HTMLButtonElement>(".button--seal")!;
    if (!seal.disabled) await user.click(seal);
    expect(await screen.findByRole("heading", { name: /Рівень піднято/ })).toBeInTheDocument();
    const panel = document.querySelector<HTMLElement>(".levelup")!;
    await explore(user, panel, { rounds: 3, skip: /^До листа/ });
    await user.click(screen.getByRole("button", { name: "До листа" }));
    await waitFor(() => expect(window.location.hash).toBe(`#/character/${ids["cleric-5"]}`));
  });

  it("says there's nothing to take at level 20", async () => {
    override("GET", `/api/v1/characters/${ids["fighter-1"]}/level-up`, {
      status: 200,
      body: { name: "Ветеран", version: 9, can_level_up: false, plans: [] },
    });
    const { user } = await renderApp(`#/character/${ids["fighter-1"]}/level-up`);
    expect(await screen.findByText(/на 20 рівні/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "← До листа" }));
  });

  it("explains a refused level-up", async () => {
    override("POST", `/api/v1/characters/${ids["fighter-1"]}/level-up`, {
      status: 422,
      body: { detail: "Оберіть характеристику" },
    });
    const { user } = await openLevelUp("fighter-1");
    await explore(user, document.querySelector("main") as HTMLElement, { rounds: 3 });
  });

  it("goes back to the sheet", async () => {
    const { user } = await openLevelUp("cleric-5");
    await user.click(screen.getAllByRole("button", { name: /до листа/ })[0]);
    await waitFor(() => expect(window.location.hash).toBe(`#/character/${ids["cleric-5"]}`));
  });

  it("offers homebrew subclasses after the books, with their own brief", async () => {
    const url = `/api/v1/characters/${ids["fighter-2-wizard-3"]}/level-up`;
    const recorded = lookup("GET", url, undefined)!;
    const body = structuredClone(recorded.body) as {
      plans: { class_key: string; subclass: { options: unknown[]; homebrew_status?: string } | null }[];
    };
    const fighter = body.plans.find((plan) => plan.class_key === "fighter")!;
    fighter.subclass!.homebrew_status = "unavailable";
    fighter.subclass!.options.push({
      id: "hb:hb-a5hd0m3kwe@2",
      name_en: "Ash Domain",
      name_uk: "Домен попелу",
      description_uk: "Жерці попелу шанують згарища.",
      features: [
        {
          name_en: "Попіл",
          name_uk: "Попіл",
          level: 3,
          new: true,
          text: "Ви бачите крізь дим.",
          text_uk: "Ви бачите крізь дим.",
        },
        { name_en: "Жар", name_uk: "Жар", level: 7, text: "Жар не пече вас." },
      ],
      homebrew: { key: "hb:hb-a5hd0m3kwe@2", system: "Інша система: A5E" },
      homebrew_credit: {
        source_line: "Джерело: Example Book, Example Press",
        license_name: "CC-BY-4.0",
        license_url: "https://creativecommons.org/licenses/by/4.0/",
      },
      spells: { mode: "expanded", by_level: { "3": ["Burning Hands", "Faerie Fire"] } },
    });
    override("GET", `${url}$`, { status: 200, body });
    const { user } = await renderApp(`#${url.replace("/api/v1/characters", "/character")}`);
    await user.click(await screen.findByRole("button", { name: /Воїн \(Fighter\) 2 → 3/ }));
    expect(await screen.findByText(/показано лише підкласи з книг/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Домен попелу/ }));
    expect(await screen.findByText(/з homebrew.voronin.app, не з книг/)).toBeInTheDocument();
    expect(screen.getByText(/Додаткові закляття у списку/)).toBeInTheDocument();
    expect(screen.getByText(/3 рівень: Burning Hands, Faerie Fire/)).toBeInTheDocument();
    expect(screen.getByText(/Джерело: Example Book/)).toBeInTheDocument();
    expect(screen.getByText("Ви бачите крізь дим.")).toBeInTheDocument();
  });

  it("offers library feats from homebrew and sends the choice", async () => {
    const url = `/api/v1/characters/${ids["fighter-2-wizard-3"]}/level-up`;
    const recorded = lookup("GET", url, undefined)!;
    const body = structuredClone(recorded.body) as Record<string, unknown>;
    body.homebrew_feats = {
      status: "ok",
      options: [
        {
          key: "hb:hb-f2tgm5k7qa@1",
          name: "Загартований дорогою",
          name_en: "Road-Hardened",
          text: "Роки на дорогах загартували вас.",
          prerequisite: "Сила 13",
          choices: [
            { id: "asi", kind: "ability", count: 1, options: ["str", "dex"] },
            { id: "langs", kind: "proficiency", count: 2, options: null },
          ],
          homebrew: { key: "hb:hb-f2tgm5k7qa@1", system: null },
          homebrew_credit: null,
        },
      ],
    };
    const plans = body.plans as { class_key: string; subclass: unknown; asi: unknown }[];
    const fighter = plans.find((plan) => plan.class_key === "fighter")!;
    fighter.subclass = null;
    fighter.asi = { slots: 1, taken: 0, pending: true };
    override("GET", `${url}$`, { status: 200, body });
    override("POST", `${url}$`, { status: 422, body: { detail: "перевірка" } });
    const { user } = await renderApp(`#${url.replace("/api/v1/characters", "/character")}`);
    await user.click(await screen.findByRole("button", { name: /Воїн \(Fighter\) 2 → 3/ }));
    await user.click(await screen.findByRole("radio", { name: /риса замість/ }));
    await user.click(await screen.findByRole("button", { name: /Загартований дорогою/ }));
    expect(screen.getByText(/Вимога: Сила 13/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Спритність" }));
    await user.click(screen.getByRole("button", { name: "Спритність" }));
    await user.click(screen.getByRole("button", { name: "Спритність" }));
    await user.type(screen.getByRole("textbox"), "Ельфійська, Гномська");
    await user.click(document.querySelector<HTMLButtonElement>(".button--seal")!);
    await waitFor(() => expect(requests.some((item) => item.method === "POST" && item.url === url)).toBe(true));
    const sent = requests.find((item) => item.method === "POST" && item.url === url)!.body as Record<string, unknown>;
    expect(sent.feat_key).toBe("hb:hb-f2tgm5k7qa@1");
    expect(sent.effect_choices).toEqual({ asi: ["dex"], langs: ["Ельфійська", "Гномська"] });
  });

  it("says why library feats are missing", async () => {
    const url = `/api/v1/characters/${ids["fighter-2-wizard-3"]}/level-up`;
    const body = structuredClone(lookup("GET", url, undefined)!.body) as Record<string, unknown>;
    body.homebrew_feats = { status: "no_id", options: [] };
    override("GET", `${url}$`, { status: 200, body });
    const { user } = await renderApp(`#${url.replace("/api/v1/characters", "/character")}`);
    await user.click(await screen.findByRole("button", { name: /Wizard\) 3 → 4/ }));
    await user.click(await screen.findByRole("radio", { name: /риса замість/ }));
    expect(await screen.findByText(/ввійдете через id.voronin.app/)).toBeInTheDocument();
  });

  it("offers the level's new invocations with their texts and sends the picks", async () => {
    const url = warlockPlanWithInvocations();
    const { user } = await renderApp(`#${url.replace("/api/v1/characters", "/character")}`);
    await user.click(await screen.findByRole("button", { name: /Чаклун \(Warlock\) 1 → 2/ }));
    expect(await screen.findByRole("heading", { name: /Вибори класу/ })).toBeInTheDocument();
    expect(screen.getByText(/Містичні виклики \(Eldritch Invocations\): 0 з 2/)).toBeInTheDocument();
    // Виклик з передумовою вищого рівня — сірий.
    expect(screen.getByRole("button", { name: /Піднесений крок/ })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: /Чари впливу/ }));
    await user.click(screen.getByRole("button", { name: /Броня тіней/ }));
    // Опис обраного видно одразу, не лише в підказці.
    expect(screen.getByText(/Ви отримуєте володіння навичками Обман/)).toBeInTheDocument();
    expect(screen.getByText(/Містичні виклики \(Eldritch Invocations\): 2 з 2/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Броня тіней/ }));
    await user.click(screen.getByRole("button", { name: /Броня тіней/ }));
    // Чаклун з еталона ще без покровителя: рівень просить його обрати.
    await user.click(screen.getByRole("button", { name: /Fiend/ }));
    await user.click(document.querySelector<HTMLButtonElement>(".button--seal")!);
    await waitFor(() => expect(requests.some((item) => item.method === "POST" && item.url === url)).toBe(true));
    const sent = requests.find((item) => item.method === "POST" && item.url === url)!.body as Record<string, unknown>;
    expect(sent.class_choices).toEqual({
      "warlock:Eldritch Invocations": ["Beguiling Influence", "Armor of Shadows"],
    });
  });

  it("sends no class choices when nothing was picked", async () => {
    const url = warlockPlanWithInvocations();
    const { user } = await renderApp(`#${url.replace("/api/v1/characters", "/character")}`);
    await user.click(await screen.findByRole("button", { name: /Чаклун \(Warlock\) 1 → 2/ }));
    await screen.findByRole("heading", { name: /Вибори класу/ });
    // Чаклун з еталона ще без покровителя: рівень просить його обрати.
    await user.click(screen.getByRole("button", { name: /Fiend/ }));
    await user.click(document.querySelector<HTMLButtonElement>(".button--seal")!);
    await waitFor(() => expect(requests.some((item) => item.method === "POST" && item.url === url)).toBe(true));
    const sent = requests.find((item) => item.method === "POST" && item.url === url)!.body as Record<string, unknown>;
    expect(sent.class_choices).toBeUndefined();
  });

  it("says when the plan can't be loaded", async () => {
    override("GET", `/api/v1/characters/${ids["cleric-5"]}/level-up`, { status: 500, body: { detail: "збій" } });
    await renderApp(`#/character/${ids["cleric-5"]}/level-up`);
    expect(await screen.findByText(/збій/)).toBeInTheDocument();
  });
});
