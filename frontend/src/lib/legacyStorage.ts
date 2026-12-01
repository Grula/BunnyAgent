/**
 * BunnyAgent was called CrabAgent. What the browser saved under the old names (the login,
 * the theme, panel widths, the last Work tab) is copied to the new names once, before the
 * app starts, so nothing is lost. The old keys are left in place; a new key that already
 * exists is never overwritten.
 */
const RENAMES: ReadonlyArray<readonly [string, string]> = [
  ["crab_token", "bunny_token"],
  ["crabagent", "bunnyagent"],
];

export function adoptLegacyStorage(storage: Storage | undefined = globalThis.localStorage): void {
  if (!storage) return;
  try {
    const keys = Array.from({ length: storage.length }, (_, index) => storage.key(index)).filter(
      (key): key is string => key !== null,
    );
    for (const key of keys) {
      const rename = RENAMES.find(([oldPrefix]) => key.startsWith(oldPrefix));
      if (!rename) continue;
      const newKey = rename[1] + key.slice(rename[0].length);
      const value = storage.getItem(key);
      if (value !== null && storage.getItem(newKey) === null) storage.setItem(newKey, value);
    }
  } catch {
    // Storage blocked (private mode, disabled site data): nothing to carry over.
  }
}
