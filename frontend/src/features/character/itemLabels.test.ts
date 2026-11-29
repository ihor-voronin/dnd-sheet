import { describe, expect, it } from "vitest";

import { weightOf } from "./inventory";
import { attackItemLabel } from "./uk";

const entry = (weight: string) => ({ id: "x", name_en: "x", data: { weight } });

describe("weightOf", () => {
  it.each([
    ["3 lb.", 3],
    ["1 ½ lb.", 1.5],
    ["1/4 lb.", 0.25],
    ["5 lb. (full)", 5],
    ["", 0],
  ])("%s → %s", (weight, pounds) => {
    expect(weightOf(entry(weight))).toBe(pounds);
  });
});

describe("attackItemLabel", () => {
  it("shows the book weapon under the item's own name", () => {
    expect(attackItemLabel({ name_en: "Меч угоди", base_name_en: "Longsword" })).toBe("Меч угоди (довгий меч)");
  });

  it("is the plain item label without a base weapon", () => {
    expect(attackItemLabel({ name_en: "Меч угоди" })).toBe("Меч угоди");
  });
});
