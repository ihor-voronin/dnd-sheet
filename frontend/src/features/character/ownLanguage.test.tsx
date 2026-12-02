import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { EffectChoicePicker } from "./effects";

describe("мова «будь-яка»: свій текст поруч зі списком", () => {
  it("вписана мова стає варіантом і зберігається", () => {
    const save = vi.fn();
    render(
      <EffectChoicePicker
        choice={{ key: "hb:x@1#lang", count: 1, options: ["common", "elvish"], chosen: [], custom: true }}
        onSave={save}
      />,
    );
    expect(screen.getByRole("button", { name: "ельфійська" })).toBeInTheDocument();
    fireEvent.change(screen.getByRole("textbox", { name: "Інша мова" }), { target: { value: "мова духа" } });
    fireEvent.click(screen.getByRole("button", { name: "Додати" }));
    expect(screen.getByRole("button", { name: "мова духа" })).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(screen.getByRole("button", { name: "Зберегти" }));
    expect(save).toHaveBeenCalledWith(["мова духа"]);
  });

  it("без custom поля для своєї мови немає", () => {
    render(
      <EffectChoicePicker choice={{ key: "k", count: 1, options: ["str", "dex"], chosen: [] }} onSave={vi.fn()} />,
    );
    expect(screen.queryByRole("textbox", { name: "Інша мова" })).toBeNull();
  });
});
