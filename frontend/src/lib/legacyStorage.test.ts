// @vitest-environment jsdom
import { beforeEach, expect, it } from "vitest";
import { adoptLegacyStorage } from "./legacyStorage";

beforeEach(() => localStorage.clear());

it("carries the login and settings saved under CrabAgent's names over", () => {
  localStorage.setItem("crab_token", "jwt-123");
  localStorage.setItem("crabagent.theme", "dark");
  localStorage.setItem("crabagent_work_chat_width", "520");

  adoptLegacyStorage();

  expect(localStorage.getItem("bunny_token")).toBe("jwt-123");
  expect(localStorage.getItem("bunnyagent.theme")).toBe("dark");
  expect(localStorage.getItem("bunnyagent_work_chat_width")).toBe("520");
  expect(localStorage.getItem("crab_token")).toBe("jwt-123");  // left in place
});

it("never overwrites a value saved under the new name", () => {
  localStorage.setItem("crabagent.theme", "dark");
  localStorage.setItem("bunnyagent.theme", "light");

  adoptLegacyStorage();

  expect(localStorage.getItem("bunnyagent.theme")).toBe("light");
});

it("survives storage that throws", () => {
  const blocked = { get length(): number { throw new Error("blocked"); } } as unknown as Storage;
  expect(() => adoptLegacyStorage(blocked)).not.toThrow();
});
