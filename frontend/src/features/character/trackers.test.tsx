import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { renderApp } from "../../test/render";
import { override, requests } from "../../test/setup";
import { body, ids } from "../../test/tape";
import type { SheetTracker, SheetViewPayload, TrackerPreset } from "../wizard/types";

const PRESETS: TrackerPreset[] = [
  {
    key: "counter",
    system: "Загальні",
    name: "Лічильник",
    description: "Число з кнопками ±.",
    trackers: [{ name: "Лічильник", kind: "counter", min: 0, max: null }],
  },
  {
    key: "drakkenheim-contamination",
    system: "Dungeons of Drakkenheim (Ghostfire Gaming)",
    name: "Забруднення",
    description: "Скільки отрути делерію накопичив персонаж.",
    trackers: [{ name: "Забруднення", kind: "track", min: 0, max: 6 }],
  },
];

const CONTAMINATION: SheetTracker = {
  id: "t1",
  name: "Забруднення",
  kind: "track",
  value: 2,
  min: 0,
  max: 6,
  start: 0,
  levels: [
    { at: 2, label: "Рівень 2", text: "Кашель і сірий наліт.", mark: null },
    { at: 6, label: "Рівень 6", text: "Кінець.", mark: "final" },
  ],
  recharge: "never",
  recharge_to: "start",
  recharge_by: null,
  group: null,
  unit: null,
  description: "За мотивами кампанії.",
  print: null,
  preset: "drakkenheim-contamination",
  level: { at: 2, label: "Рівень 2", text: "Кашель і сірий наліт.", mark: null },
  next_level: { at: 6, label: "Рівень 6", text: "Кінець.", mark: "final" },
  modifier: null,
  prints_value: true,
};

const sent = (method: string, suffix: string) =>
  requests.filter((item) => item.method === method && item.url.includes(suffix)).map((item) => item.body);

describe("campaign trackers", () => {
  it("adds a preset by system, shows its level and moves the value", async () => {
    const characterId = ids["cleric-5"];
    const sheet = body<{ sheet: SheetViewPayload }>("GET", `/api/v1/characters/${characterId}`).sheet;
    const withTracker = { ...sheet, trackers: [CONTAMINATION] };
    override("GET", "/api/v1/characters/tracker-presets", { status: 200, body: { presets: PRESETS, kinds: [] } });
    override("POST", `/api/v1/characters/${characterId}/trackers`, {
      status: 200,
      body: { sheet: withTracker, version: sheet.character.version, tracker_ids: ["t1"] },
    });
    override("PATCH", `/api/v1/characters/${characterId}/trackers/t1`, (request) => {
      const value = (request as { value: number }).value;
      return { status: 200, body: { sheet: { ...withTracker, trackers: [{ ...CONTAMINATION, value }] }, version: 1 } };
    });

    const { user } = await renderApp(`#/character/${characterId}`);
    await user.click(await screen.findByRole("button", { name: "+ Трекер" }));
    const picker = document.querySelector(".tracker-add") as HTMLElement;
    expect(await within(picker).findByText("Dungeons of Drakkenheim (Ghostfire Gaming)")).toBeInTheDocument();
    await user.click(within(picker).getByRole("button", { name: "Забруднення" }));
    await waitFor(() =>
      expect(sent("POST", "/trackers")[0]).toEqual({
        preset: "drakkenheim-contamination",
        version: expect.any(Number),
      }),
    );

    const row = (await screen.findByText("Рівень 2", { selector: ".tracker__level" })).closest(
      ".tracker",
    ) as HTMLElement;
    expect(within(row).getByText("2/6")).toBeInTheDocument();
    await user.click(within(row).getByRole("button", { name: /Забруднення/, expanded: false }));
    expect(within(row).getByText("Кашель і сірий наліт.")).toBeInTheDocument();
    expect(within(row).getByText(/Далі: Рівень 6 — з 6 \(кінцевий\)/)).toBeInTheDocument();

    await user.click(within(row).getByRole("button", { name: "Забруднення: 3" }));
    await waitFor(() => expect(sent("PATCH", "/trackers/t1")[0]).toEqual({ value: 3, version: expect.any(Number) }));
  });

  it("asks for both bounds when a track is made by hand", async () => {
    const { user } = await renderApp(`#/character/${ids["cleric-5"]}`);
    override("GET", "/api/v1/characters/tracker-presets", { status: 200, body: { presets: PRESETS, kinds: [] } });
    await user.click(await screen.findByRole("button", { name: "+ Трекер" }));
    await user.click(await screen.findByRole("button", { name: "Свій трекер…" }));
    const form = document.querySelector(".tracker-form") as HTMLElement;
    await user.type(within(form).getByPlaceholderText(/Наприклад/), "Порча");
    await user.selectOptions(within(form).getByRole("combobox", { name: "Вид" }), "track");
    await user.click(within(form).getByRole("button", { name: "Зберегти" }));
    expect(await within(form).findByText(/мають бути обидві межі/)).toBeInTheDocument();
    expect(sent("POST", "/trackers")).toEqual([]);
  });
});
