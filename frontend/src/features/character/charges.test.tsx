import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ChargesCounter } from "./charges";

const WAND = { max: 7, used: 2, left: 5, recharge: "+1d6+1 на світанку", on_empty: "к20: на 1 розсипається" };

describe("charges counter", () => {
  it("spends and returns a charge within the maximum", async () => {
    const onChange = vi.fn();
    render(<ChargesCounter charges={WAND} disabled={false} onChange={onChange} />);
    expect(screen.getByText("заряди 5/7")).toBeInTheDocument();
    await userEvent.click(screen.getByTitle("Витратити заряд"));
    await userEvent.click(screen.getByTitle("Повернути заряд"));
    expect(onChange.mock.calls).toEqual([[3], [1]]);
    expect(screen.queryByText(/розсипається/)).toBeNull();
  });

  it("warns on the last charge and stops at the edges", () => {
    render(<ChargesCounter charges={{ ...WAND, used: 7, left: 0 }} disabled={false} onChange={vi.fn()} />);
    expect(screen.getByText(/розсипається/)).toBeInTheDocument();
    expect(screen.getByTitle("Витратити заряд")).toBeDisabled();
    render(
      <ChargesCounter charges={{ ...WAND, used: 0, left: 7, on_empty: null }} disabled={false} onChange={vi.fn()} />,
    );
    expect(screen.getAllByTitle("Повернути заряд")[1]).toBeDisabled();
  });
});
