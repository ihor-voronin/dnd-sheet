import { describe, expect, it } from "vitest";

import { splitLabel } from "./CharacterCard";

describe("splitLabel", () => {
  it("splits the English name off the Ukrainian one", () => {
    expect(splitLabel("Маг (Wizard)")).toEqual(["Маг", "Wizard"]);
  });

  it("keeps brackets that belong to the Ukrainian name", () => {
    expect(splitLabel("Людина (варіант) (Variant Human)")).toEqual(["Людина (варіант)", "Variant Human"]);
  });

  it("splits on the dash and keeps the English brackets", () => {
    expect(splitLabel("Драконороджений (хроматичний) — Dragonborn (Chromatic)")).toEqual([
      "Драконороджений (хроматичний)",
      "Dragonborn (Chromatic)",
    ]);
  });

  it("leaves English-only and unbracketed names whole", () => {
    expect(splitLabel("Vedalken (Ведалкен)")).toEqual(["Vedalken (Ведалкен)", null]);
    expect(splitLabel("Ведалкен")).toEqual(["Ведалкен", null]);
  });
});
