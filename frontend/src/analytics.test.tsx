import { screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { analyticsPath } from "./App";
import { track, trackView } from "./analytics";
import { renderApp } from "./test/render";

function consent(value: "granted" | "denied" | null) {
  const gtag = vi.fn();
  window.gtag = gtag;
  window.VoConsent = { get: () => value, open: vi.fn(), set: vi.fn() };
  return gtag;
}

afterEach(() => {
  delete window.gtag;
  delete window.VoConsent;
});

describe("analytics", () => {
  it("sends nothing without consent, not even into the queue", () => {
    const gtag = consent(null);
    trackView("/character/:id");
    track("pdf_export");
    expect(gtag).not.toHaveBeenCalled();
    consent("denied");
    track("share_create");
    expect(window.gtag).not.toHaveBeenCalled();
  });

  it("with consent sends path templates and generic titles, events in snake_case", () => {
    const gtag = consent("granted");
    trackView("/character/:id");
    track("wizard_step", { step: "class" });
    const page = { page_location: `${window.location.origin}/character/:id`, page_title: "Лист персонажа" };
    expect(gtag).toHaveBeenCalledWith("set", page);
    expect(gtag).toHaveBeenCalledWith("event", "page_view", page);
    expect(gtag).toHaveBeenLastCalledWith("event", "wizard_step", { step: "class" });
  });

  it("sends the current page when consent comes mid-session", () => {
    consent(null);
    trackView("/create");
    const gtag = consent("granted");
    document.dispatchEvent(new CustomEvent("vo:consent", { detail: "granted" }));
    expect(gtag).toHaveBeenCalledWith("event", "page_view", {
      page_location: `${window.location.origin}/create`,
      page_title: "Створення персонажа",
    });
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

  it("the app reports the page view with the template, never the real id", async () => {
    const gtag = consent("granted");
    await renderApp("#/character/some-real-id");
    await waitFor(() => expect(gtag).toHaveBeenCalledWith("event", "page_view", expect.anything()));
    expect(JSON.stringify(gtag.mock.calls)).toContain("/character/:id");
    expect(JSON.stringify(gtag.mock.calls)).not.toContain("some-real-id");
    expect(screen.queryByText("some-real-id")).toBeNull();
  });

  it("the footer reopens the consent banner", async () => {
    await renderApp("#/");
    const button = await screen.findByRole("button", { name: "Налаштування cookies" });
    expect(button.hasAttribute("data-consent-open")).toBe(true);
  });
});
