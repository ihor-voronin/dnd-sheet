import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { SheetEffect } from "../wizard/types";

import { EffectSenseRows, EffectsCard, HomebrewSpeciesCard } from "./effects";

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

describe("effect choices", () => {
  it("asks once per choice and saves exactly the count", async () => {
    const user = userEvent.setup();
    const onChoose = vi.fn();
    const choice = { key: "x/feat/road#asi", count: 1, options: ["str", "dex"], chosen: [] };
    render(
      <EffectsCard
        onChoose={onChoose}
        effects={[
          effect({ id: "asi", kind: "ability", text: "Характеристика на вибір +1", active: false, choice }),
          effect({
            id: "langs",
            kind: "proficiency",
            text: "Мови",
            active: false,
            choice: { key: "x/feat/road#langs", count: 2, options: null, chosen: [] },
          }),
        ]}
      />,
    );
    const save = screen.getAllByRole("button", { name: "Зберегти" });
    expect(save[0]).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Сила" }));
    await user.click(screen.getByRole("button", { name: "Спритність" }));
    expect(screen.getByRole("button", { name: "Спритність" })).toHaveAttribute("aria-pressed", "true");
    await user.click(save[0]);
    expect(onChoose).toHaveBeenCalledWith("x/feat/road#asi", ["dex"]);
    await user.type(screen.getByRole("textbox"), "Ельфійська, Гномська");
    await user.click(save[1]);
    expect(onChoose).toHaveBeenCalledWith("x/feat/road#langs", ["Ельфійська", "Гномська"]);
  });

  it("picks several and keeps only the last ones beyond the count", async () => {
    const user = userEvent.setup();
    const onChoose = vi.fn();
    const choice = { key: "k", count: 2, options: ["stealth", "arcana", "fire"], chosen: ["stealth"] };
    render(<EffectsCard onChoose={onChoose} effects={[effect({ id: "s", kind: "proficiency", choice })]} />);
    await user.click(screen.getByRole("button", { name: "Магія" }));
    await user.click(screen.getByRole("button", { name: /вогонь|вогн/i }));
    await user.click(screen.getByRole("button", { name: "Магія" }));
    await user.click(screen.getByRole("button", { name: "Скритність" }));
    await user.click(screen.getByRole("button", { name: "Зберегти" }));
    expect(onChoose).toHaveBeenCalledWith("k", expect.arrayContaining(["stealth"]));
  });
});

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

describe("effect sense rows", () => {
  it("lists other senses, speeds, immunities and vulnerabilities", () => {
    render(
      <ul>
        <EffectSenseRows
          sheet={{
            tremorsense: 30,
            truesight: 10,
            speeds: { fly: 40, swim: 20 },
            immunities: ["poison"],
            vulnerabilities: ["radiant"],
            condition_immunities: ["frightened", "odd"],
          }}
        />
      </ul>,
    );
    for (const text of ["Відчуття вібрацій", "Істинний зір", "Політ", "Плавання", "Імунітет", "Вразливість"]) {
      expect(screen.getByText(text)).toBeInTheDocument();
    }
    expect(screen.getByText("переляканий, odd")).toBeInTheDocument();
  });

  it("shows nothing without them", () => {
    const { container } = render(
      <ul>
        <EffectSenseRows sheet={{}} />
      </ul>,
    );
    expect(container.querySelectorAll("li")).toHaveLength(0);
  });
});

describe("homebrew species card", () => {
  it("shows traits and the credit of each homebrew part", () => {
    render(
      <HomebrewSpeciesCard
        parts={[
          {
            key: "hb:hb-hmdw2oryw2@1",
            name: "Котолюд",
            traits: [{ name: "Котячі кігті", text: "Природна зброя.", level: 1 }],
            credit: null,
          },
        ]}
      />,
    );
    expect(screen.getByText(/Котолюд/)).toBeInTheDocument();
    expect(screen.getByText("Котячі кігті")).toBeInTheDocument();
    expect(screen.getByText("homebrew · в. 1")).toBeInTheDocument();
  });
});
