import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { SheetEffect } from "../wizard/types";

import { EffectsCard } from "./effects";

const SOURCE = {
  kind: "item",
  key: "dmg-2014/item/cloak-of-protection",
  label: "Плащ захисту",
  line: "від предмета «Плащ захисту»",
};

function effect(extra: Partial<SheetEffect>): SheetEffect {
  return {
    id: "ac",
    kind: "armor_class",
    text: "КЗ +1",
    source: SOURCE,
    homebrew: false,
    active: true,
    reason: null,
    partial: false,
    credit: null,
    ...extra,
  };
}

describe("effects card", () => {
  it("groups effects by source and greys what doesn't work yet", () => {
    render(
      <EffectsCard
        effects={[
          effect({}),
          effect({ id: "saves", text: "+1 до усіх рятівних кидків", partial: true }),
          effect({
            id: "spores",
            kind: "note",
            text: "Спори",
            homebrew: true,
            active: false,
            reason: "діє з вищого рівня",
            source: {
              kind: "class",
              key: "hb:hb-s3vh7c2wne@1",
              label: "Тиха варта",
              line: "від підкласу «Тиха варта»",
            },
          }),
        ]}
      />,
    );
    expect(screen.getByText("від предмета «Плащ захисту»")).toBeInTheDocument();
    expect(screen.getByText("КЗ +1")).toBeInTheDocument();
    expect(screen.getByText(/Частково автоматично/)).toBeInTheDocument();
    const off = screen.getByText("Спори").closest("li");
    expect(off).toHaveClass("effects-list__off");
    expect(screen.getByText(/діє з вищого рівня/)).toBeInTheDocument();
    expect(screen.getByText("homebrew · в. 1")).toBeInTheDocument();
  });
});
