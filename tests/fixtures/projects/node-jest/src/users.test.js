const { isAdult, displayName } = require("./users");

test("isAdult at 18", () => {
  expect(isAdult({ age: 18 })).toBe(true);
});

test("displayName joins first and last", () => {
  expect(displayName({ first: "Ada", last: "Lovelace" })).toBe("Ada Lovelace");
});
