import { displayBounds } from "./proof";

test("maximization bounds reverse order and sign into physical units", () => {
  const input = { normalization: "minimization_key", objective: "reusable_remnant", lower: -800, upper: -200 };
  expect(displayBounds(input)).toMatchObject({ lower: 200, upper: 800 });
  expect(input.lower).toBe(-800);
});

test("certified max optimum has matching physical bounds", () => {
  expect(displayBounds({ normalization: "minimization_key", objective: "reusable_remnant", lower: -400, upper: -400 }))
    .toMatchObject({ lower: 400, upper: 400 });
});

test("minimization bounds retain their certified order", () => {
  const bounds = { normalization: "minimization_key", objective: "material_cost", lower: 100, upper: 300 };
  expect(displayBounds(bounds)).toEqual(bounds);
});

test("historic unclassified bounds are not silently reinterpreted", () => {
  const bounds = { objective: "reusable_remnant", lower: -800, upper: -200 };
  expect(displayBounds(bounds)).toEqual(bounds);
});

test("absent bounds remain absent", () => expect(displayBounds(null)).toBeNull());
