import { describe, expect, it } from "vitest";
import { parseAmount } from "../src/currency";

describe("parseAmount", () => {
  it.each([["$1,200.50", 1200.5], ["12", 12], ["-3.20", -3.2], ["USD 1,000,000", 1000000]])("%s", (text, value) => {
    expect(parseAmount(text)).toBe(value);
  });
  it.each(["", "abc"])("rejects %s", (text) => {
    expect(() => parseAmount(text)).toThrow();
  });
});
