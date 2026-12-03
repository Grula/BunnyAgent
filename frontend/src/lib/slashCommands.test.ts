import { describe, expect, it } from "vitest";
import { allCommands, isBuiltin, matchCommands, parseSlash, pickByName, slashQuery } from "./slashCommands";

describe("slash commands", () => {
  it("offers the menu only while a command name is being typed", () => {
    expect(slashQuery("/")).toBe("");
    expect(slashQuery("/mo")).toBe("mo");
    expect(slashQuery("/git:co")).toBe("git:co");
    expect(slashQuery("/model gpt")).toBeNull();
    expect(slashQuery("hello /model")).toBeNull();
    expect(slashQuery("/etc/hosts")).toBeNull();
  });

  it("lists names starting with the query before names containing it", () => {
    const commands = allCommands([]);
    expect(matchCommands("e", commands).map((c) => c.name).slice(0, 3)).toEqual(["effort", "export", "new"]);
    expect(matchCommands("zzz", commands)).toEqual([]);
  });

  it("adds custom commands after the built-ins, never shadowing one", () => {
    const commands = allCommands([
      { name: "review", description: "Review", argument_hint: "<file>", source: "project" },
      { name: "model", description: "Mine", argument_hint: "", source: "user" },
    ]);
    expect(commands.filter((c) => c.name === "model")).toHaveLength(1);
    expect(commands[commands.length - 1]).toEqual({ name: "review", description: "Review", argumentHint: "<file>", source: "project" });
    expect(isBuiltin("model")).toBe(true);
    expect(isBuiltin("review")).toBe(false);
  });

  it("parses a command and its arguments, not paths", () => {
    expect(parseSlash("/model deepseek-flash")).toEqual({ name: "model", args: "deepseek-flash" });
    expect(parseSlash(" /goal ship it\nby Friday ")).toEqual({ name: "goal", args: "ship it\nby Friday" });
    expect(parseSlash("/new")).toEqual({ name: "new", args: "" });
    expect(parseSlash("/etc/hosts")).toBeNull();
    expect(parseSlash("see /new")).toBeNull();
  });

  it("picks an exact name, else the only partial match", () => {
    const models = ["deepseek-flash", "deepseek-pro", "gpt-5"];
    const names = (m: string) => [m];
    expect(pickByName("GPT-5", models, names).match).toBe("gpt-5");
    expect(pickByName("flash", models, names).match).toBe("deepseek-flash");
    expect(pickByName("deepseek", models, names)).toEqual({ candidates: ["deepseek-flash", "deepseek-pro"] });
    expect(pickByName("", models, names)).toEqual({ candidates: [] });
  });
});
