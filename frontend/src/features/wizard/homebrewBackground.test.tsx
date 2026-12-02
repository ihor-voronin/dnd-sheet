import { TooltipProvider } from "@radix-ui/react-tooltip";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { BackgroundStep } from "./steps";
import type { BackgroundOptions } from "./types";

const OPTIONS: BackgroundOptions = {
  homebrew_status: "ok",
  alignments: [],
  class_skills: null,
  species_skills: null,
  backgrounds: [
    {
      key: "hb:hb-cs7ndk3m2q@2",
      name_en: "Crime Syndicate Member",
      name_uk: "Член злочинного синдикату",
      source_id: "homebrew",
      skill_proficiencies: ["culture", "deception"],
      tool_proficiencies: ["thieves' tools"],
      skill_any: 0,
      tools_any: 0,
      languages_any_standard: 0,
      languages: ["thieves' cant"],
      feature_en: "Criminal Contact",
      description: "Ви виросли серед злочинців.",
      description_uk: "Ви виросли серед злочинців.",
      equipment: [],
      money: { gp: 15 },
      choices: [{ id: "skill", kind: "proficiency", category: "skill", count: 1, options: ["insight", "persuasion"] }],
      homebrew: { key: "hb:hb-cs7ndk3m2q@2", system: null },
      homebrew_credit: null,
    },
  ],
};

describe("крок «Передісторія»: передісторія з homebrew", () => {
  it("показує позначку, названі мови й Культуру та надсилає вибір ефекту", () => {
    const submit = vi.fn();
    render(
      <QueryClientProvider client={new QueryClient()}>
        <TooltipProvider>
          <BackgroundStep
            answers={{ background_key: "hb:hb-cs7ndk3m2q@2", alignment: null, picks: [] }}
            options={OPTIONS}
            busy={false}
            onSubmit={submit}
          />
        </TooltipProvider>
      </QueryClientProvider>,
    );
    expect(screen.getAllByText(/Член злочинного синдикату/).length).toBeGreaterThan(0);
    expect(screen.getByText(/Культура/)).toBeInTheDocument();
    expect(screen.getByText(/злодійський жаргон/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Проникливість" }));
    fireEvent.click(screen.getByRole("button", { name: /Далі: спорядження/ }));
    expect(submit).toHaveBeenCalledWith(expect.objectContaining({ effect_choices: { skill: ["insight"] } }));
  });
});
