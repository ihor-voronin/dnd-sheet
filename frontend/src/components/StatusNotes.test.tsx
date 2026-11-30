import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ApiError } from "../api";

import { NotFound, loadErrorText } from "./StatusNotes";

describe("loadErrorText", () => {
  it("explains a deploy, a lost connection and passes other messages through", () => {
    expect(loadErrorText(new ApiError("x", 503))).toMatch(/Сайт саме оновлюється/);
    expect(loadErrorText(new TypeError("Failed to fetch"))).toMatch(/Немає звʼязку/);
    expect(loadErrorText(new ApiError("Персонажа немає", 404))).toBe("Персонажа немає");
    expect(loadErrorText("дивне")).toBe("дивне");
  });
});

describe("NotFound", () => {
  it("goes back when there is history, home when there isn't", async () => {
    const user = userEvent.setup();
    const onHome = vi.fn();
    const back = vi.spyOn(window.history, "back").mockImplementation(() => undefined);
    const length = vi.spyOn(window.history, "length", "get");

    render(<NotFound onHome={onHome} />);
    length.mockReturnValue(3);
    await user.click(screen.getByRole("button", { name: "Назад" }));
    expect(back).toHaveBeenCalledOnce();

    length.mockReturnValue(1);
    await user.click(screen.getByRole("button", { name: "Назад" }));
    expect(onHome).toHaveBeenCalledOnce();
    back.mockRestore();
    length.mockRestore();
  });
});
