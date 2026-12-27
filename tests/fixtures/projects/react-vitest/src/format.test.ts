import { describe, expect, it } from "vitest";
import { formatPrice, pluralize } from "./format";

describe("formatPrice", () => {
  it("formats cents as dollars", () => {
    expect(formatPrice(1999)).toBe("$19.99");
  });
});

describe("pluralize", () => {
  it("keeps the singular for one", () => {
    expect(pluralize(1, "item")).toBe("1 item");
  });
  it("adds an s otherwise", () => {
    expect(pluralize(3, "item")).toBe("3 items");
  });
});
