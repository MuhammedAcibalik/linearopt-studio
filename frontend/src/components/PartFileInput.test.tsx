import { act, useState } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { PartFileInput } from "@/components/PartFileInput";
import { I18nProvider } from "@/lib/i18n";

function Picker({ changed }: { changed: (file?: File) => void }) {
  const [file, setFile] = useState<File>();
  return <PartFileInput file={file} onFile={(next) => { setFile(next); changed(next); }} />;
}

describe("industrial file picker", () => {
  let host: HTMLDivElement;
  let root: Root;
  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    localStorage.clear();
    host = document.createElement("div");
    document.body.append(host);
    root = createRoot(host);
  });

  afterEach(() => {
    act(() => root.unmount());
    host.remove();
    localStorage.clear();
    vi.unstubAllGlobals();
  });

  function choose(name: string) {
    const control = host.querySelector<HTMLInputElement>("input[type=file]")!;
    const file = new File(["code,length_mm,quantity"], name);
    Object.defineProperty(control, "files", { configurable: true, value: [file] });
    act(() => control.dispatchEvent(new Event("change", { bubbles: true })));
    return file;
  }

  it("announces the selected Turkish filename and restores focus on removal", () => {
    const changed = vi.fn();
    act(() => root.render(<I18nProvider><Picker changed={changed} /></I18nProvider>));
    const trigger = host.querySelector("button")!;
    const notice = host.querySelector<HTMLElement>("[role=status]")!;
    expect(trigger.getAttribute("aria-describedby")).toBe(notice.id);
    expect(notice.textContent).toBe("Dosya seçilmedi.");
    const file = choose("Alüminyum ölçüleri.xlsx");
    expect(notice.querySelector("bdi")?.textContent).toBe(file.name);
    expect(changed).toHaveBeenCalledWith(file);
    act(() => host.querySelector<HTMLButtonElement>("button:nth-of-type(2)")!.click());
    expect(notice.textContent).toBe("Dosya seçilmedi.");
    expect(document.activeElement).toBe(trigger);
    expect(changed).toHaveBeenLastCalledWith(undefined);
    choose(file.name);
    expect(notice.textContent).toBe(file.name);
  });

  it("renders English and treats displayed file names as text", () => {
    localStorage.setItem("lo.lang", "en");
    act(() => root.render(<I18nProvider><Picker changed={vi.fn()} /></I18nProvider>));
    const notice = host.querySelector("[role=status]")!;
    expect(notice.textContent).toBe("No file selected.");
    choose("<script>\u202E.csv");
    expect(notice.textContent).toBe("<script>\ufffd.csv");
    expect(notice.querySelector("script")).toBeNull();
    expect(host.querySelector("button")?.textContent).toBe("Change file");
  });
});
