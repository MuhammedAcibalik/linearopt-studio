import { memo, useEffect, useLayoutEffect, useRef, useState } from "react";
import { useI18n, type Lang } from "@/lib/i18n";
import type { CuttingPatternData, SegmentKind } from "@/types/api";
import { partColor, partColors } from "./partColor";

const FILL: Record<SegmentKind, string> = {
  part: "var(--cut-part)",
  kerf: "var(--cut-kerf)",
  head_trim: "var(--cut-head)",
  tail_trim: "var(--cut-head)",
  remnant: "var(--cut-remnant)",
  scrap: "var(--cut-scrap)",
};

export const KIND_LABEL: Record<Lang, Record<SegmentKind, string>> = {
  tr: {
    part: "Parça",
    kerf: "Testere payı",
    head_trim: "Baş kırpma",
    tail_trim: "Son kırpma",
    remnant: "Kullanılabilir artık",
    scrap: "Fire",
  },
  en: {
    part: "Part",
    kerf: "Kerf",
    head_trim: "Head trim",
    tail_trim: "Tail trim",
    remnant: "Reusable remnant",
    scrap: "Scrap",
  },
};

function texture(kind: SegmentKind) {
  if (kind === "remnant") return "var(--remnant-hatch)";
  if (kind === "scrap") return "repeating-linear-gradient(45deg, #ffcca9 0 4px, #fca377 4px 6px)";
  return FILL[kind];
}

const LEGEND_KINDS: readonly SegmentKind[] = ["part", "kerf", "head_trim", "remnant", "scrap"];

export const Legend = () => {
  const { lang } = useI18n();
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-2 text-xs text-muted-foreground" data-testid="cutting-legend">
      {LEGEND_KINDS.map((k) => (
        <li key={k} className="inline-flex items-center gap-1.5">
          <span
            className="inline-block h-2.5 w-3.5 rounded-sm"
            style={{ background: k === "part" ? `linear-gradient(90deg,${partColors[2]} 33%,${partColors[1]} 33% 66%,${partColors[0]} 66%)` : texture(k) }} aria-hidden="true"
          />
          {k === "head_trim" ? (lang === "tr" ? "Kırpma" : "Trim") : KIND_LABEL[lang][k]}
        </li>
      ))}
    </ul>
  );
};

export interface CuttingBarProps {
  pattern: Pick<CuttingPatternData, "id" | "stock_length" | "segments">;
  zoom?: number;
  remnantPatternId: string;
  measurements?: React.ReactNode;
}

// Shared by all bars in a page. Filled stripes stay proportional even in a
// non-uniform SVG viewport, where a stroked path would change thickness.
export function CuttingPatternHatch({ id }: { id: string }) {
  return <svg className="absolute" width="0" height="0" aria-hidden="true">
    <defs>
      <pattern id={id} patternUnits="userSpaceOnUse" width="1.3" height="8" viewBox="0 0 8 8" preserveAspectRatio="none">
        <path d="M0 0H8V8H0Z" fill="#c6f5e4" />
        <path d="M0 0H2L0 2ZM0 8V6L6 0H8V2L2 8Z" fill="#83d6b9" />
      </pattern>
    </defs>
  </svg>;
}

// Keep the intrinsic text measurable even while it is hidden. Batch all
// layout reads before writes so a long code cannot displace its dimension.
function fitCaptions(node: HTMLElement) {
  const labels = Array.from(node.querySelectorAll<HTMLElement>("[data-caption]"), caption => ({
    caption, fits: caption.offsetWidth + 6 <= (caption.parentElement?.clientWidth ?? 0),
  }));
  for (const { caption, fits } of labels) caption.toggleAttribute("data-crowded", !fits);
}

export const CuttingBar = memo(function CuttingBar({ pattern, zoom = 1, remnantPatternId, measurements }: CuttingBarProps) {
  const { lang, mm } = useI18n();
  const tr = lang === "tr";
  const { stock_length: stockLength, segments } = pattern;
  const track = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const [width, setWidth] = useState(0);
  const [index, setIndex] = useState(-1);
  const selected = segments[index];
  const percent = (units: number) => units / stockLength * 100;
  const label = tr ? `Desen ${pattern.id}, stok uzunluğu ${mm(stockLength)}` : `Pattern ${pattern.id}, stock length ${mm(stockLength)}`;
  const select = (i: number) => setIndex(Math.max(0, Math.min(segments.length - 1, i)));
  const close = () => {
    setIndex(-1);
    trigger.current?.focus({ preventScroll: true });
  };
  useLayoutEffect(() => {
    if (track.current) fitCaptions(track.current);
  }, [width, lang, segments]);
  useEffect(() => {
    const node = track.current;
    if (!node) return;
    const fit = () => fitCaptions(node);
    let frame = 0;
    // Observe once for the lifetime of the bar. Fit the existing captions
    // before paint and defer changes to React's label list to the next frame.
    const observer = new ResizeObserver(([entry]) => {
      if (!entry) return;
      fit();
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => setWidth(entry.contentRect.width));
    });
    observer.observe(node);
    document.fonts?.addEventListener("loadingdone", fit);
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
      document.fonts?.removeEventListener("loadingdone", fit);
    };
  }, []);
  useEffect(() => {
    const scroller = track.current?.parentElement;
    if (!scroller || !selected || zoom === 1) return;
    const center = width * (selected.start + selected.length / 2) / stockLength;
    if (center < scroller.scrollLeft || center > scroller.scrollLeft + scroller.clientWidth) {
      scroller.scrollTo({ left: center - scroller.clientWidth / 2 });
    }
  }, [selected, width, stockLength, zoom]);

  return (
    <div onKeyDown={event => {
      if (!selected || event.altKey || event.metaKey || event.ctrlKey) return;
      switch (event.key) {
        case "ArrowLeft": select(index - 1); break;
        case "ArrowRight": select(index + 1); break;
        case "Home": select(0); break;
        case "End": select(segments.length - 1); break;
        case "Escape": close(); break;
        default: return;
      }
      event.preventDefault();
    }}>
      <div className="pattern-scroll table-wrap" data-testid={`cutting-bar-${pattern.id}`}
        role={zoom > 1 ? "region" : undefined} aria-label={zoom > 1 ? label : undefined}
        tabIndex={zoom > 1 ? 0 : undefined}>
        <div ref={track} className="pattern-track" style={{ width: `${zoom * 100}%` }}>
          <svg className="pattern-svg" viewBox="0 0 100 52" preserveAspectRatio="none"
            role="img" aria-label={label} width="100%" height={52}
            onClick={event => {
              const bounds = event.currentTarget.getBoundingClientRect();
              const at = Math.min(stockLength - 1, Math.floor((event.clientX - bounds.left) / bounds.width * stockLength));
              const i = segments.findIndex(s => s.start <= at && at < s.start + s.length);
              if (i !== -1) {
                select(i);
                trigger.current?.focus({ preventScroll: true });
              }
            }}>
            {segments.map((s, i) => (
              <rect key={i} x={percent(s.start)} y={0} width={percent(s.length)} height={52}
                data-start-units={s.start} data-length-units={s.length}
                fill={s.kind === "part" ? partColor(s.part ?? "") : s.kind === "remnant" ? `url(#${remnantPatternId})` : FILL[s.kind]}>
                <title>{`${KIND_LABEL[lang][s.kind]}${s.part ? " " + s.part : ""} · ${mm(s.length)} @ ${mm(s.start)}`}</title>
              </rect>
            ))}
          </svg>
          <div className="pattern-labels" aria-hidden="true">
            {segments.map((s, i) => {
              const pixels = width * s.length / stockLength;
              if (s.kind !== "part" && s.kind !== "remnant" && s.kind !== "scrap") return null;
              if (pixels < 18 && s.kind !== "scrap") return null;
              const length = mm(s.length);
              const code = s.kind === "part" ? s.part : s.kind === "remnant" && tr ? "Artık" : s.kind === "remnant" ? "Remnant" : KIND_LABEL[lang][s.kind];
              return <span key={i} className="absolute flex flex-col items-center justify-center overflow-hidden"
                style={{ left: `${percent(s.start)}%`, width: `${percent(s.length)}%`, height: "100%",
                  background: s.kind === "scrap" ? texture(s.kind) : undefined }}>
                {code && <strong className="whitespace-nowrap" data-caption="code">{code}</strong>}
                <span className="whitespace-nowrap text-xs" data-caption="length">{length}</span>
              </span>;
            })}
            {selected && <span className="no-print absolute" style={{
              left: `${percent(selected.start)}%`, width: `${percent(selected.length)}%`,
              height: "100%", boxShadow: "inset 0 0 0 2px #143ca3, 0 0 0 1px #143ca3",
            }} />}
          </div>
          <div className="relative flex justify-between text-xs text-muted-foreground" aria-hidden="true"
            style={{ background: "repeating-linear-gradient(to right,#a1b0c7 0 1px,transparent 1px 2.5%) top/100% 5px no-repeat", paddingTop: 6 }}>
            {segments.map((s, i) => s.kind === "kerf" && <span key={i} className="absolute"
              style={{ left: `${percent(s.start + s.length / 2)}%`, top: 0, height: 7, borderLeft: "1px solid var(--cut-kerf)" }} />)}
            <span>0</span>
            {width > 220 && (width >= 560 ? [1, 2, 3] : [2]).map(tick => {
              const position = stockLength * tick / 4;
              return Number.isInteger(position) && <span key={tick} className="absolute"
                style={{ left: `${tick * 25}%`, transform: "translateX(-50%)" }}>{mm(position)}</span>;
            })}
            <span>{mm(stockLength)}</span>
          </div>
        </div>
      </div>
      <div className={`no-print flex flex-wrap items-center gap-2 text-xs ${selected ? "notice-info mt-2 rounded-md p-2" : ""}`}>
        <button type="button" ref={trigger} className="text-link min-h-9" aria-expanded={!!selected} aria-keyshortcuts="ArrowLeft ArrowRight Home End Escape"
          onClick={() => selected ? close() : select(Math.max(0, segments.findIndex(s => s.kind === "part")))}>
          {selected ? (tr ? "Kapat" : "Close") : (tr ? "Kesimi incele" : "Inspect cut")}
          <span className="sr-only"> {pattern.id}</span>
        </button>
        {!selected && measurements}
        {selected && <>
          <button type="button" className="button button-icon" aria-label={tr ? "Önceki bölüm" : "Previous segment"}
            aria-disabled={index === 0} onClick={() => select(index - 1)}>←</button>
          <output className="min-w-0 flex-1 text-center" aria-live="polite" data-testid={`measurement-${pattern.id}`}>
            <strong className="wrap-anywhere">{index + 1}/{segments.length} · {KIND_LABEL[lang][selected.kind]} {selected.part} · {mm(selected.length)}</strong>
            <span className="block"><span className="whitespace-nowrap">{mm(selected.start)}</span> → <span className="whitespace-nowrap">{mm(selected.start + selected.length)}</span></span>
          </output>
          <button type="button" className="button button-icon" aria-label={tr ? "Sonraki bölüm" : "Next segment"}
            aria-disabled={index === segments.length - 1} onClick={() => select(index + 1)}>→</button>
        </>}
      </div>
    </div>
  );
});

export function SegmentDetails({ segments }: { segments: CuttingPatternData["segments"] }) {
  const { lang, mm, num } = useI18n();
  const [shown, setShown] = useState(40);
  const tr = lang === "tr";
  const startLabel = tr ? "Başlangıç" : "Start";
  const lengthLabel = tr ? "Uzunluk" : "Length";
  return (
    <div className="mt-3">
      <div className="table-wrap">
        <table className="data-table segment-table" role="table">
          <thead><tr>
            <th scope="col">{tr ? "Kesim bölümü" : "Segment"}</th>
            <th scope="col" className="text-right">{startLabel}</th>
            <th scope="col" className="text-right">{lengthLabel}</th>
          </tr></thead>
          <tbody role="rowgroup">{segments.slice(0, shown).map((segment, i) => (
            <tr key={i} role="row">
              <td role="cell">{KIND_LABEL[lang][segment.kind]}{segment.part && ` · ${segment.part}`}</td>
              <td role="cell" className="text-right">
                <span className="segment-field" aria-hidden="true">{startLabel}</span>
                <span className="segment-number">{mm(segment.start)}</span>
              </td>
              <td role="cell" className="text-right">
                <span className="segment-field" aria-hidden="true">{lengthLabel}</span>
                <span className="segment-number">{mm(segment.length)}</span>
              </td>
            </tr>
          ))}</tbody>
        </table>
      </div>
      {shown < segments.length && <button type="button" className="button mt-3" onClick={() => setShown(shown + 40)}>
        {tr ? `Sonraki bölümleri göster (${num(shown)}/${num(segments.length)})` : `Show more segments (${num(shown)}/${num(segments.length)})`}
      </button>}
    </div>
  );
}
