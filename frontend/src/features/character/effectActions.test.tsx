import { describe, expect, it } from "vitest";

import type { SheetViewPayload } from "../wizard/types";

import { effectActionRows } from "./actions";

const RESOURCE = {
  key: "effect:x/item/wand:breath",
  name_en: "Подих",
  class_key: "effect",
  class_name: "Wand",
  level: 1,
  total: 2,
  used: 0,
  recharge: "short",
  action: "action",
};

function sheet(actions: NonNullable<SheetViewPayload["effect_actions"]>): SheetViewPayload {
  return { effect_actions: actions, feature_resources: [RESOURCE] } as unknown as SheetViewPayload;
}

describe("effect action rows", () => {
  it("shows the save, damage, cost and source of an item's action", () => {
    const [breath, ram, feature] = effectActionRows(
      sheet([
        {
          id: "a",
          kind: "action",
          name: "Подих",
          text: "Конус вогню.",
          activation: "action",
          range: "конус 15 фт",
          attack_bonus: null,
          save: { ability: "dex", dc: 12 },
          damage: { dice: "2d6+3", type: "fire" },
          cost_charges: null,
          resource_key: RESOURCE.key,
          source: "від предмета «Wand»",
          homebrew: false,
        },
        {
          id: "b",
          kind: "action",
          name: "Таран",
          text: "x",
          activation: "bonus",
          range: "",
          attack_bonus: 7,
          save: null,
          damage: { dice: "2d10", type: null },
          cost_charges: 2,
          resource_key: null,
          source: "від предмета «Ring»",
          homebrew: false,
        },
        {
          id: "c",
          kind: "feature",
          name: "Щастя",
          text: "y",
          activation: "special",
          range: "",
          attack_bonus: null,
          save: null,
          damage: null,
          cost_charges: 5,
          resource_key: null,
          source: "від риси «Lucky»",
          homebrew: true,
        },
      ]),
    );
    expect(breath).toMatchObject({ hit: "КС 12 DEX", range: "конус 15 фт", actionType: "action", limited: true });
    expect(breath.resource?.key).toBe(RESOURCE.key);
    expect(breath.notes).toBe("від предмета «Wand»");
    expect(ram).toMatchObject({
      hit: "+7",
      damage: "2d10",
      actionType: "bonus",
      attack: true,
      notes: "2 заряди · від предмета «Ring»",
    });
    expect(feature).toMatchObject({
      typeLabel: "Уміння",
      hit: "—",
      damage: "—",
      actionType: "other",
      notes: "5 зарядів · від риси «Lucky»",
    });
  });

  it("is empty without effect actions", () => {
    expect(effectActionRows({ feature_resources: [] } as unknown as SheetViewPayload)).toEqual([]);
  });
});
