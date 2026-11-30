import { screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { analyticsPath } from "./App";
import { track, trackView } from "./analytics";
import { renderApp } from "./test/render";

function consent() {
  const voConsent = {
    get: vi.fn(() => "granted" as const),
    open: vi.fn(),
    set: vi.fn(),
    page: vi.fn(),
    event: vi.fn(),
  };
  window.VoConsent = voConsent;
  return voConsent;
}

afterEach(() => {
  delete window.VoConsent;
});

describe("analytics", () => {
  it("does nothing while consent.js isn't there", () => {
    expect(() => {
      trackView("/character/:id");
      track("pdf_export");
    }).not.toThrow();
  });

  it("hands consent.js path templates, generic titles and snake_case events", () => {
    const voConsent = consent();
    trackView("/character/:id");
    track("wizard_step", { step: "class" });
    track("share_create");
    expect(voConsent.page).toHaveBeenCalledWith("/character/:id", "Лист персонажа");
    expect(voConsent.event).toHaveBeenCalledWith("wizard_step", { step: "class" });
    expect(voConsent.event).toHaveBeenCalledWith("share_create", undefined);
  });

  it("sends the current page again when consent comes mid-session", () => {
    const voConsent = consent();
    trackView("/create");
    voConsent.page.mockClear();
    document.dispatchEvent(new CustomEvent("vo:consent", { detail: "denied" }));
    expect(voConsent.page).not.toHaveBeenCalled();
    document.dispatchEvent(new CustomEvent("vo:consent", { detail: "granted" }));
    expect(voConsent.page).toHaveBeenCalledWith("/create", "Створення персонажа");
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
    const voConsent = consent();
    await renderApp("#/character/some-real-id");
    await waitFor(() => expect(voConsent.page).toHaveBeenCalledWith("/character/:id", "Лист персонажа"));
    expect(JSON.stringify(voConsent.page.mock.calls)).not.toContain("some-real-id");
    expect(screen.queryByText("some-real-id")).toBeNull();
  });

  it("the footer reopens the consent banner", async () => {
    await renderApp("#/");
    const button = await screen.findByRole("button", { name: "Налаштування cookies" });
    expect(button.hasAttribute("data-consent-open")).toBe(true);
  });
});
