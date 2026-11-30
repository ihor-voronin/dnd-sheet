import { describe, expect, it, vi } from "vitest";

import { PRODUCTION_HOST, errorOptions, startErrorReporting } from "./errors";

const init = vi.fn();
vi.mock("@sentry/react", () => ({ init }));

const DSN = "https://key@stats.voronin.app/errors/2";

describe("error reporting", () => {
  it("starts only on the production host with a DSN from the server, without PII, tracing or replay", async () => {
    const config = vi.fn(async () => ({ errors_dsn: DSN }));
    expect(await startErrorReporting("localhost", config, "abc1234")).toBe(false);
    expect(config).not.toHaveBeenCalled();
    expect(await startErrorReporting(PRODUCTION_HOST, async () => ({ errors_dsn: null }), "abc1234")).toBe(false);
    expect(
      await startErrorReporting(
        PRODUCTION_HOST,
        async () => {
          throw new Error("offline");
        },
        "abc1234",
      ),
    ).toBe(false);
    expect(init).not.toHaveBeenCalled();

    expect(await startErrorReporting(PRODUCTION_HOST, config, "abc1234")).toBe(true);
    expect(init).toHaveBeenCalledWith({
      dsn: DSN,
      release: "abc1234",
      environment: "production",
      sendDefaultPii: false,
      tracesSampleRate: 0,
    });
  });

  it("leaves the release out when the build has no sha", () => {
    expect(errorOptions("dsn", "")?.release).toBeUndefined();
    expect(errorOptions(undefined, "abc")).toBeNull();
  });
});
