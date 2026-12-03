import type { ProviderModels } from "../hooks/useModelSelector";

const legacyEfforts = ["low", "medium", "high"];

type ProviderRef = { name: string; type: string; is_default: boolean };

function modelEntry(providerModels: ProviderModels[], providers: ProviderRef[], providerName: string | null, model: string) {
  const provider = providers.find((p) => p.name === providerName) ?? (providerName ? undefined : providers.find((p) => p.is_default));
  return { provider, entry: providerModels.find((p) => p.provider.name === provider?.name)?.models.find((m) => m.id === model) };
}

/** The effort levels the model accepts: the ones its provider publishes, else low/medium/high. */
export function reasoningOptions(providerModels: ProviderModels[], providers: ProviderRef[], providerName: string | null, model: string): string[] {
  const { provider, entry } = modelEntry(providerModels, providers, providerName, model);
  if (provider?.type === "opencode-go") return [];
  return entry?.reasoning_efforts ?? legacyEfforts;
}

/** The model's own default level, when its provider publishes one. */
export function reasoningDefault(providerModels: ProviderModels[], providers: ProviderRef[], providerName: string | null, model: string): string {
  return modelEntry(providerModels, providers, providerName, model).entry?.default_reasoning_effort ?? "";
}

/**
 * The level to send: the user's choice when the model has it, else the model's own default,
 * else medium, else the first. Never silently the first when a default exists: DeepSeek's
 * first level is "none", which turns thinking off.
 */
export function effectiveEffort(selected: string, options: string[], modelDefault = ""): string {
  if (options.includes(selected)) return selected;
  if (modelDefault && options.includes(modelDefault)) return modelDefault;
  return options.includes("medium") ? "medium" : options[0] ?? "";
}
