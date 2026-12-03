// @vitest-environment jsdom
import { describe, expect, it, vi } from "vitest";

vi.mock("../hooks/useSettingsData", () => ({ useSettingsData: () => ({}) }));

describe("settings tab from the address", () => {
  it("opens the tab a link names, and only a real one", async () => {
    const { settingsTabFromHash } = await import("./SettingsPage");
    expect(settingsTabFromHash("#/settings/hooks")).toBe("hooks");
    expect(settingsTabFromHash("#/settings")).toBeNull();
    expect(settingsTabFromHash("#/settings/nope")).toBeNull();
  });
});
