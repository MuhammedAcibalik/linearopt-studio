import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/lib/i18n";
import { CuttingBar, type CuttingBarProps } from "./CuttingPattern";
import { partColor } from "./partColor";

const pattern: CuttingBarProps["pattern"] = {
  id: "S1", stock_length: 100000000,
  segments: [
    { kind: "part", part: "PROF-01", start: 0, length: 50000000 },
    { kind: "kerf", start: 50000000, length: 1 },
    { kind: "remnant", start: 50000001, length: 49999999 },
  ],
};

describe("cut inspection", () => {
  let host: HTMLDivElement;
  let root: Root;
  let trigger: HTMLButtonElement;
  const reading = () => host.querySelector("output")?.textContent;
  const key = (value: string) => act(() => {
    trigger.dispatchEvent(new KeyboardEvent("keydown", { bubbles: true, key: value }));
  });

  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    vi.stubGlobal("ResizeObserver", class {
      observe() {}
      disconnect() {}
    });
    localStorage.setItem("lo.lang", "tr");
    host = document.createElement("div");
    document.body.append(host);
    root = createRoot(host);
    act(() => root.render(<I18nProvider>
      <CuttingBar pattern={pattern} remnantPatternId="hatch" />
    </I18nProvider>));
    trigger = host.querySelector("button")!;
  });

  afterEach(() => {
    act(() => root.unmount());
    host.remove();
    localStorage.clear();
    vi.unstubAllGlobals();
  });

  it("keeps the true width of a 0.01 mm kerf at the stock limit", () => {
    const kerf = host.querySelectorAll("rect")[1]!;
    expect(Number(kerf.getAttribute("x"))).toBe(50);
    expect(Number(kerf.getAttribute("width"))).toBeCloseTo(0.000001, 12);
    act(() => trigger.click());
    expect(reading()).toContain("PROF-01");
    key("ArrowRight");
    expect(reading()).toContain("Testere payı");
    expect(reading()).toContain("500.000 mm → 500.000,01 mm");
    key("End");
    key("ArrowRight");
    expect(reading()).toContain("Kullanılabilir artık");
    key("Home");
    key("ArrowLeft");
    expect(reading()).toContain("1/3");
    key("Escape");
    expect(reading()).toBeUndefined();
    expect(document.activeElement).toBe(trigger);
  });

  it("resolves an exact shared boundary to the following segment", () => {
    const svg = host.querySelector("svg")!;
    vi.spyOn(svg, "getBoundingClientRect").mockReturnValue(new DOMRect(30, 0, 500, 52));
    act(() => { svg.dispatchEvent(new MouseEvent("click", { bubbles: true, clientX: 280 })); });
    expect(reading()).toContain("0,01 mm");
    act(() => { svg.dispatchEvent(new MouseEvent("click", { bubbles: true, clientX: 530 })); });
    expect(reading()).toContain("3/3");
  });

  it("uses the same code colors in the input preview and the plan", () => {
    expect(host.querySelector("rect")?.getAttribute("fill")).toBe(partColor("PROF-01"));
    expect(new Set(["A120", "B240", "C360"].map(partColor)).size).toBe(3);
  });
});
