import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { BookChip, bookLabel, bookOfId } from "./BookChip";

describe("чип книги", () => {
  it("книги dnd — за source_id або першим сегментом id", () => {
    expect(bookLabel({ source_id: "phb-2014" })).toBe("Книга гравця");
    expect(bookLabel({ entry_id: "xgte/spell/toll-the-dead" })).toBe("Ксанатар");
    expect(bookLabel({ id: "tcoe/feat/fey-touched" })).toBe("Таша");
    expect(bookOfId("hb:hb-aaaaaaaaaa@1")).toBeNull();
    expect(bookLabel({ source_id: "custom" })).toBe("");
  });

  it("homebrew — коротка назва книги, власний запис — «homebrew» (без дубля поруч із позначкою)", () => {
    const credit = { chip: "Tome of Heroes", document_title: "Tome of Heroes" };
    expect(bookLabel({ homebrew: "hb:x@1", homebrew_credit: credit })).toBe("Tome of Heroes");
    expect(bookLabel({ homebrew: "hb:x@1" })).toBe("homebrew");
    expect(bookLabel({ homebrew: "hb:x@1" }, true)).toBe("");
    render(<BookChip item={{ homebrew: { key: "hb:x@1" }, homebrew_credit: { document_short: "Deep Magic" } }} />);
    expect(screen.getByText("Deep Magic")).toHaveAttribute("title", "Книга: Deep Magic");
  });
});
