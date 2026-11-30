import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { EditableNumber } from "./editing";

describe("EditableNumber", () => {
  it("shows modifiers with a sign, like the paper sheet", () => {
    render(<EditableNumber value={3} title="Ініціатива" signed onSave={() => undefined} />);
    expect(screen.getByRole("button", { name: "+3" })).toBeInTheDocument();
  });

  it("keeps the minus and leaves plain numbers unsigned", () => {
    render(
      <>
        <EditableNumber value={-1} title="Навичка" signed onSave={() => undefined} />
        <EditableNumber value={30} title="Швидкість" suffix=" фт" onSave={() => undefined} />
      </>,
    );
    expect(screen.getByRole("button", { name: "-1" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "30 фт" })).toBeInTheDocument();
  });
});
