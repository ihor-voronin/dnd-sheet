import { screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { analyticsPath } from "./App";
import { track, trackView } from "./analytics";
import { renderApp } from "./test/render";

afterEach(() => {
  delete window.umami;
  vi.useRealTimers();
});

describe("analytics", () => {
  it("sends events and path templates when Umami is there", () => {
    const umami = { track: vi.fn() };
    window.umami = umami;
    track("pdf-export");
    track("wizard-step", { step: "class" });
    trackView("/character/:id");
    expect(umami.track).toHaveBeenNthCalledWith(1, "pdf-export");
    expect(umami.track).toHaveBeenNthCalledWith(2, "wizard-step", { step: "class" });
    const payload = umami.track.mock.calls[2][0] as (props: Record<string, unknown>) => Record<string, unknown>;
    expect(payload({ url: "/#/character/real-id", title: "x" })).toEqual({ url: "/character/:id", title: "x" });
  });

  it("waits for the deferred script and gives up quietly without it", () => {
    vi.useFakeTimers();
    track("share-create");
    const umami = { track: vi.fn() };
    window.umami = umami;
    vi.advanceTimersByTime(600);
    expect(umami.track).toHaveBeenCalledWith("share-create");
    delete window.umami;
    track("pdf-export");
    vi.advanceTimersByTime(11_000);
    expect(() => vi.runOnlyPendingTimers()).not.toThrow();
  });

  it("maps routes to templates without ids or tokens and skips OAuth", () => {
    expect(analyticsPath({ name: "character", id: "abc", tab: "spells" })).toBe("/character/:id");
    expect(analyticsPath({ name: "levelup", id: "abc" })).toBe("/character/:id/level-up");
    expect(analyticsPath({ name: "shared", token: "secret" })).toBe("/s/:token");
    expect(analyticsPath({ name: "oauth", request: "r" })).toBeNull();
    expect(analyticsPath({ name: "home" })).toBe("/");
    expect(analyticsPath({ name: "create" })).toBe("/create");
    expect(analyticsPath({ name: "bugs" })).toBe("/bugs");
    expect(analyticsPath({ name: "mcp" })).toBe("/mcp");
    expect(analyticsPath({ name: "notfound" })).toBe("/404");
    expect(analyticsPath({ name: "kb" })).toBeNull();
  });

  it("the app reports the page view with the template", async () => {
    const umami = { track: vi.fn() };
    window.umami = umami;
    await renderApp("#/character/some-real-id");
    await waitFor(() => expect(umami.track).toHaveBeenCalled());
    const payload = umami.track.mock.calls[0][0] as (props: Record<string, unknown>) => Record<string, unknown>;
    expect(payload({}).url).toBe("/character/:id");
    expect(JSON.stringify(umami.track.mock.calls)).not.toContain("some-real-id");
    expect(screen.queryByText("some-real-id")).toBeNull();
  });
});
