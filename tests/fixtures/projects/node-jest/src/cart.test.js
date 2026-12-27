const { subtotal, applyDiscount, total } = require("./cart");

const CART = [
  { price: 10, quantity: 2 },
  { price: 5, quantity: 1 },
];

describe("cart", () => {
  test("subtotal adds price times quantity", () => {
    expect(subtotal(CART)).toBe(25);
  });

  test("applyDiscount takes a percentage off", () => {
    expect(applyDiscount(100, 10)).toBeCloseTo(90);
  });

  test("applyDiscount rejects bad percentages", () => {
    expect(() => applyDiscount(100, 120)).toThrow(RangeError);
  });

  test("total applies the discount and rounds", () => {
    expect(total(CART, 20)).toBe(20);
  });
});
