import { TooltipProvider } from "@radix-ui/react-tooltip";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { BackgroundStep } from "./steps";
import type { BackgroundOptions } from "./types";

const OPTIONS: BackgroundOptions = {
  homebrew_status: "hidden",
  alignments: [],
  class_skills: null,
  species_skills: null,
  backgrounds: [
    {
      key: "haunted one",
      name_en: "Haunted One",
      source_id: "VRGR",
      skill_proficiencies: [],
      tool_proficiencies: [],
      skill_any: 0,
      skill_choices: [{ count: 2, from: ["arcana", "investigation", "religion", "survival"] }],
      tools_any: 0,
      languages_any_standard: 1,
      languages_custom_any: [{ count: 1, text_uk: "одна екзотична мова" }],
      feature_en: "Heart of Darkness",
      description: "",
      equipment: [],
      money: {},
    },
  ],
};

function renderStep(submit: (body: unknown) => void) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <BackgroundStep
          answers={{ background_key: "haunted one", alignment: null, picks: [] }}
          options={OPTIONS}
          busy={false}
          onSubmit={submit}
        />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("крок «Передісторія»: навички з переліку книги", () => {
  it("пропонує лише навички з переліку й не пускає далі, доки не обрано обидві", () => {
    const submit = vi.fn();
    renderStep(submit);
    expect(screen.getByText(/2 з: Магія, Розслідування, Релігія, Виживання/)).toBeInTheDocument();
    expect(screen.getByText("Навички передісторії — 0 з 2")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Скритність/ })).not.toBeInTheDocument();
    const next = screen.getByRole("button", { name: /Далі: спорядження/ });
    expect(next).toBeDisabled();

    fireEvent.click(screen.getByRole("button", { name: /^Магія/ }));
    fireEvent.click(screen.getByRole("button", { name: /^Релігія/ }));
    fireEvent.click(screen.getByRole("button", { name: /^Виживання/ })); // третя — понад ліміт
    expect(screen.getByText("Навички передісторії — 2 з 2")).toBeInTheDocument();
    fireEvent.click(next);
    expect(submit).toHaveBeenCalledWith(
      expect.objectContaining({
        picks: [
          { kind: "skill", value: "arcana", source: { kind: "background", key: "haunted one" } },
          { kind: "skill", value: "religion", source: { kind: "background", key: "haunted one" } },
        ],
      }),
    );
  });
});
