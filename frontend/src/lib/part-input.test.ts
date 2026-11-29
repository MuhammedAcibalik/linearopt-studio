import { describe, expect, test } from "vitest";
import { parsePastedParts, parseQuantity, validateParts } from "./part-input";

describe("bulk part input", () => {
  test("counts Unicode code points at the part code limit", () => {
    const code = "📐".repeat(64);
    expect(parsePastedParts(`${code}\t100\t2`).rows[0]?.code).toBe(code);
    expect(parsePastedParts(`${code}📐\t100\t2`).issues).toEqual([{ line: 1, code: "code" }]);
  });

  test("preserves physical quantities and supported paste delimiters", () => {
    const { rows, issues } = parsePastedParts("A\t1,25\t50000\tAluminum\r\nB;2;50000\nC  3.100  0");
    expect(issues).toEqual([]);
    expect(rows).toEqual([
      { code: "A", length_mm: "1.25", quantity: "50000", material: "Aluminum" },
      { code: "B", length_mm: "2", quantity: "50000", material: "DEFAULT" },
      { code: "C", length_mm: "3.100", quantity: "0", material: "DEFAULT" },
    ]);
  });

  test("accepts unquoted comma CSV and preserves source lines after a header", () => {
    const header = "\uFEFFcode,length_mm,quantity,material";
    expect(parsePastedParts(header + "\r\nPR-001,12.25,400,AL").rows).toEqual([
      { code: "PR-001", length_mm: "12.25", quantity: "400", material: "AL" },
    ]);
    expect(parsePastedParts(header + "\nPR-001,12,invalid,AL").issues).toEqual([{ line: 2, code: "quantity" }]);
    expect(parsePastedParts('"PR-001",12,400').issues).toEqual([{ line: 1, code: "shape" }]);
    expect(parsePastedParts("PR-001  12,25  400").rows[0]?.length_mm).toBe("12.25");
  });

  test("reports source line numbers without applying the valid subset", () => {
    const { rows, issues } = parsePastedParts("A;12;3\n\nBROKEN;12\nB;12;7bad\nC;1.001;3\nD;12;3;M;EXTRA");
    expect(rows).toEqual([]);
    expect(issues).toEqual([
      { line: 3, code: "shape" },
      { line: 4, code: "quantity" },
      { line: 5, code: "length" },
      { line: 6, code: "shape" },
    ]);
  });

  test("allows mergeable canonical codes and reports conflicting dimensions", () => {
    expect(parsePastedParts("A;12;3\nA;12.00;7").issues).toEqual([]);
    expect(parsePastedParts("A;12;3\nA;13;7").issues).toEqual([{ line: 2, code: "duplicate" }]);
  });

  test("enforces row and quantity limits independently", () => {
    expect(parsePastedParts("A;12;1000000000000").issues).toEqual([]);
    expect(parsePastedParts("A;12;1000000000001").issues).toEqual([{ line: 1, code: "quantity" }]);
    const rows = Array.from({ length: 2000 }, (_, i) => `P${i};12;50`).join("\n");
    expect(parsePastedParts(rows).rows).toHaveLength(2000);
    expect(parsePastedParts(rows + "\nEXTRA;12;1").issues).toEqual([{ code: "count" }]);
    expect(parsePastedParts("").issues).toEqual([{ code: "count" }]);
  });

  test("preserves zero and explicitly rejects invalid or missing quantities", () => {
    expect(parseQuantity("0")).toBe(0);
    expect(parseQuantity(" 25,00 ")).toBe(25);
    expect(parseQuantity("")).toBeUndefined();
    expect(parseQuantity("25 leftover")).toBeUndefined();
    expect(parseQuantity("25.1")).toBeUndefined();
    expect(parseQuantity("100,000")).toBeUndefined();
    expect(parseQuantity("100.000")).toBeUndefined();
    expect(parseQuantity("100000")).toBe(100_000);
    expect(parsePastedParts("P;12;100,000").issues).toEqual([{ line: 1, code: "quantity" }]);
  });

  test("blocks a hand-edited quantity without rounding or truncation", () => {
    const result = validateParts([{ code: "P1", material: "", length_mm: " 61,50 ", quantity: "2.5" }]);
    expect(result).toEqual({ rows: [], issues: [{ line: 1, code: "quantity" }] });
  });
});
