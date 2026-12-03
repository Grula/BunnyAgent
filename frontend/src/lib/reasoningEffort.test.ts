import { describe, expect, it } from "vitest";
import { effectiveEffort, reasoningDefault, reasoningOptions } from "./reasoningEffort";
import type { ProviderModels } from "../hooks/useModelSelector";

const provider = { name: "codex", type: "chatgpt", is_default: true, display_name: "", enabled: true, base_url: "", api_key_preview: "" };
const models: ProviderModels[] = [{ provider, models: [
  { id: "a", owned_by: "chatgpt", reasoning_efforts: ["low", "high", "xhigh"] },
  { id: "b", owned_by: "chatgpt", reasoning_efforts: [] },
] }];

describe("reasoning options", () => {
  it("uses per-model metadata and selects a supported fallback", () => {
    const options = reasoningOptions(models, [provider], null, "a");
    expect(options).toEqual(["low", "high", "xhigh"]);
    expect(effectiveEffort("medium", options)).toBe("low");
    expect(effectiveEffort("xhigh", options)).toBe("xhigh");
  });
  it("handles unsupported and unknown models and OpenCode Go", () => {
    expect(reasoningOptions(models, [provider], "codex", "b")).toEqual([]);
    expect(effectiveEffort("high", [])).toBe("");
    expect(reasoningOptions(models, [provider], "codex", "unknown")).toEqual(["low", "medium", "high"]);
    expect(reasoningOptions([], [{ ...provider, type: "opencode-go" }], "codex", "a")).toEqual([]);
  });
  it("uses DeepSeek's published levels and its own default, never silently 'none'", () => {
    const deepseek = { ...provider, name: "deepseek", type: "deepseek" };
    const published: ProviderModels[] = [{ provider: deepseek, models: [
      { id: "deepseek-flash", owned_by: "deepseek", reasoning_efforts: ["none", "low", "high", "max"], default_reasoning_effort: "high" },
    ] }];
    const options = reasoningOptions(published, [deepseek], "deepseek", "deepseek-flash");
    const fallback = reasoningDefault(published, [deepseek], "deepseek", "deepseek-flash");
    expect(options).toEqual(["none", "low", "high", "max"]);
    expect(fallback).toBe("high");
    expect(effectiveEffort("medium", options, fallback)).toBe("high"); // the old default maps to the model's own
    expect(effectiveEffort("max", options, fallback)).toBe("max");
    expect(effectiveEffort("none", options, fallback)).toBe("none");
    expect(effectiveEffort("xhigh", options, "")).toBe("none"); // no default published: the first, as before
    expect(reasoningDefault(published, [deepseek], "deepseek", "unknown")).toBe("");
  });
});
