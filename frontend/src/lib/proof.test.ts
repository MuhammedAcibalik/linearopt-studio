import type { JobResult } from "@/types/api";
import { describe, expect, it, test } from "vitest";
import { displayBounds, proofView } from "./proof";
import { uiLabel } from "./i18n";
import type { BoundsInfo } from "@/types/api";

test("maximization bounds reverse order and sign into physical units", () => {
  const input: BoundsInfo = {
    normalization: "minimization_key",
    objective: "reusable_remnant",
    lower: -800,
    upper: -200,
  };
  expect(displayBounds(input)).toMatchObject({ lower: 200, upper: 800 });
  expect(input.lower).toBe(-800);
});

test("certified max optimum has matching physical bounds", () => {
  expect(
    displayBounds({
      normalization: "minimization_key",
      objective: "reusable_remnant",
      lower: -400,
      upper: -400,
    }),
  ).toMatchObject({ lower: 400, upper: 400 });
});

test("minimization bounds retain their certified order", () => {
  const bounds: BoundsInfo = {
    normalization: "minimization_key",
    objective: "material_cost",
    lower: 100,
    upper: 300,
  };
  expect(displayBounds(bounds)).toEqual(bounds);
});

test("historic unclassified bounds are not silently reinterpreted", () => {
  const bounds: BoundsInfo = {
    objective: "reusable_remnant",
    lower: -800,
    upper: -200,
  };
  expect(displayBounds(bounds)).toEqual(bounds);
});

test("absent bounds remain absent", () => {
  expect(displayBounds(null)).toBeNull();
});

describe("published proof presentation", () => {
  const witness = (
    objective_vector: NonNullable<JobResult["objective_vector"]>,
    levels: number,
    extra: Partial<JobResult> = {},
  ): JobResult => ({
    status: levels === objective_vector.length ? "GLOBAL_OPTIMAL" : "FEASIBLE_NOT_PROVEN",
    objectives: objective_vector.map(({ key }) => key),
    objective_vector,
    certification: {
      version: "lo-certifier/1.1", levels_proven: levels,
      guarantee: levels === 0 ? "unproven" : levels === objective_vector.length ? "independent_global" : "independent_prefix",
    },
    ...extra,
  });

  it("uses the published plan and exact independent stock gap instead of trusting a percentage", () => {
    const result = witness([{ key: "stock_count", value: 48537, proven: false }], 0, {
      bounds: { objective: "stock_count", lower: 47856, upper: 48537, gap: 0, normalization: "minimization_key" },
    });
    expect(proofView(result, true)).toMatchObject({
      levels: 0, inconsistent: false, bounds: [{ key: "stock_count", plan: 48537, value: 47856, gap: 681, ratio: 681 / 48537 }],
    });
  });

  const stock = witness([
    { key: "material_cost", value: 990736, proven: true },
    { key: "stock_count", value: 7288, proven: true },
    { key: "total_stock_length", value: 3613630192, proven: true },
    { key: "scrap_length", value: 49740092, proven: false },
    { key: "distinct_patterns", value: 1575, proven: false },
  ], 3, {
    certification: { version: "lo-certifier/1.1", levels_proven: 3, guarantee: "independent_prefix",
      conditional_bounds: [{ objective: "scrap_length", lower: 49676000, prefix: [990736, 7288, 3613630192] }] },
    kpis: { currency: "TRY", stock_count: 7288, pieces: 100000, utilization: 0.85, scrap_length: 49740092 },
  });

  it("accepts a conditional fire gap only under the same independently proven ordered prefix", () => {
    expect(proofView(stock, true)).toMatchObject({ levels: 3, inconsistent: false,
      bounds: [{ key: "scrap_length", plan: 49740092, value: 49676000, gap: 64092, prefix: [990736, 7288, 3613630192] }] });
    const bad = structuredClone(stock);
    bad.certification!.conditional_bounds![0]!.prefix[1] = 7289;
    expect(proofView(bad, true)).toMatchObject({ levels: 0, inconsistent: true, bounds: [] });
    expect(proofView({ ...stock, objectives: stock.objectives!.toReversed() }, true))
      .toMatchObject({ levels: 0, inconsistent: true, bounds: [] });
    expect(proofView(stock, false)).toMatchObject({ levels: 3, rows: [{ key: "material_cost", restricted: true },
      { key: "stock_count" }, { key: "total_stock_length" }, { key: "scrap_length" }, { key: "distinct_patterns" }], bounds: [] });
    expect(proofView(stock, false).rows[0]?.value).toBeUndefined();
  });

  it("uses the fixed-count scrap bound only after checking all published bounds", () => {
    const result = witness([
      { key: "stock_count", value: 12, proven: true },
      { key: "scrap_length", value: 350, proven: true },
    ], 2, {
      certified_bounds: { stock_count: 12, scrap_length: 0 },
      certification: { version: "lo-certifier/1.1", levels_proven: 2, guarantee: "independent_global",
        conditional_bounds: [{ objective: "scrap_length", lower: 350, prefix: [12] }] },
    });
    expect(proofView(result, false)).toMatchObject({ levels: 2, inconsistent: false, bounds: [
      { key: "stock_count", gap: 0 }, { key: "scrap_length", gap: 0, prefix: [12] },
    ] });
    expect(uiLabel("tr", "saturated_stock_units")).toContain("kullanılabilir artık");
    expect(uiLabel("en", "saturated_stock_units")).toContain("reusable remnant");
    result.certified_bounds!.scrap_length = 351;
    expect(proofView(result, false)).toMatchObject({ levels: 0, inconsistent: true, bounds: [] });
  });

  it("keeps max remnant in the physical direction and omits a percent", () => {
    const r = witness([{ key: "reusable_remnant", value: 1000, proven: false }], 0, {
      bounds: { objective: "reusable_remnant", lower: -1001, upper: -1000, normalization: "minimization_key" },
    });
    expect(proofView(r, true).bounds).toMatchObject([{ value: 1001, plan: 1000, gap: 1, ratio: undefined }]);
  });

  it("keeps missing, unsafe and contradictory values from claiming a proof or gap", () => {
    const vector = [{ key: "stock_count", value: 5, proven: false }] as const;
    expect(proofView(witness([...vector], 0), true)).toMatchObject({ levels: 0, inconsistent: false, bounds: [] });
    expect(proofView(witness([...vector], 0, { certified_bounds: { stock_count: 6 } }), true))
      .toMatchObject({ levels: 0, inconsistent: true, bounds: [] });
    expect(proofView(witness([{ key: "stock_count", value: 2 ** 53, proven: false }], 0,
      { certified_bounds: { stock_count: 1 } }), true)).toMatchObject({ inconsistent: true, bounds: [] });
    expect(proofView(witness([{ key: "stock_count", value: 5, proven: true }], 1,
      { certification: { version: "legacy", guarantee: "legacy_solver_report", levels_proven: 1 } }), true))
      .toMatchObject({ levels: 0, inconsistent: true });
  });
});
