import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { withHomebrew } from "../../homebrewPref";

import { HomebrewToggle } from "./homebrew";

describe("галочка «Показати homebrew»", () => {
  afterEach(() => window.localStorage.removeItem("dnd.homebrew.shown"));

  it("немає, коли homebrew на сайті вимкнено", () => {
    const { container } = render(<HomebrewToggle status="off" />);
    expect(container).toBeEmptyDOMElement();
  });

  it("додає ?homebrew=1 до запитів і перечитує крок", () => {
    const reload = vi.fn();
    render(<HomebrewToggle status="hidden" onChange={reload} />);
    expect(withHomebrew("/api/x")).toBe("/api/x");
    fireEvent.click(screen.getByRole("checkbox", { name: /Показати homebrew/ }));
    expect(reload).toHaveBeenCalledOnce();
    expect(withHomebrew("/api/x")).toBe("/api/x?homebrew=1");
    expect(withHomebrew("/api/x?a=1")).toBe("/api/x?a=1&homebrew=1");
  });
});
