import { memo, useState } from "react";
import { useI18n, type Lang } from "@/lib/i18n";
import type { CuttingPatternData, SegmentKind } from "@/types/api";

const FILL: Record<SegmentKind, string> = {
  part: "var(--cut-part)",
  kerf: "var(--cut-kerf)",
  head_trim: "var(--cut-head)",
  tail_trim: "var(--cut-tail)",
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

const LEGEND_KINDS: readonly SegmentKind[] = ["part", "kerf", "head_trim", "tail_trim", "remnant", "scrap"];

export const Legend = () => {
  const { lang } = useI18n();
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-2 text-xs text-muted-foreground" data-testid="cutting-legend">
      {LEGEND_KINDS.map((k) => (
        <li key={k} className="inline-flex items-center gap-1.5">
          <span
            className="inline-block h-2.5 w-3.5 rounded-sm"
            style={{ background: FILL[k] }} aria-hidden="true"
          />
          {KIND_LABEL[lang][k]}
        </li>
      ))}
    </ul>
  );
};

export interface CuttingBarProps {
  pattern: Pick<CuttingPatternData, "id" | "stock_length" | "segments">;
  zoom?: number;
  showRuler?: boolean;
}

export const CuttingBar = memo(function CuttingBar({ pattern, zoom = 1, showRuler }: CuttingBarProps) {
  const { lang, mm } = useI18n();
  const stockLength = pattern.stock_length;
  const barHeight = 36;
  // Large integer viewBox coordinates can saturate the browser's layout units.
  const percent = (units: number) => units / stockLength * 100;
  const label = lang === "tr" ? `Desen ${pattern.id}, stok uzunluğu ${mm(stockLength)}` : `Pattern ${pattern.id}, stock length ${mm(stockLength)}`;
  let partIndex = 0;

  return (
    <div
      className="pattern-scroll table-wrap rounded-md border bg-background p-2"
      data-testid={`cutting-bar-${pattern.id}`}
      role={zoom > 1 ? "region" : undefined} aria-label={zoom > 1 ? label : undefined}
      tabIndex={zoom > 1 ? 0 : undefined}
    >
      <div className="pattern-track" style={{ width: `${zoom * 100}%` }}>
      {showRuler && (
        <div className="pattern-ruler tnum mb-1 h-4 text-[11px] text-muted-foreground" aria-hidden="true">
          {[0, .25, .5, .75, 1].map((fraction) => (
            <span key={fraction}>
              {mm(stockLength * fraction).slice(0, -3)}
            </span>
          ))}
        </div>
      )}
      <svg
        className="pattern-svg"
        viewBox={`0 0 100 ${barHeight}`}
        preserveAspectRatio="none"
        role="img" aria-label={label}
        width="100%" height={barHeight}
      >
        {pattern.segments.map((s, i) => {
          const fill = s.kind === "part" && partIndex++ % 2 ? "var(--cut-part-alt)" : FILL[s.kind];
          return (
            <rect
              key={i}
              x={percent(s.start)}
              y={0}
              width={percent(s.length)}
              height={barHeight}
              data-start-units={s.start}
              data-length-units={s.length}
              fill={fill}
            >
              <title>
                {`${KIND_LABEL[lang][s.kind]}${s.part ? ` ${s.part}` : ""} · ${mm(s.length)} @ ${mm(s.start)}`}
              </title>
            </rect>
          );
        })}
      </svg>
      <div
        className="relative mt-1.5 h-4 text-[11px] text-muted-foreground"
        aria-hidden="true"
      >
        {pattern.segments
          .filter((s) => s.kind === "part" && percent(s.length) > 6)
          .map((s, i) => (
            <span
              key={i}
              className="tnum absolute truncate text-center"
              style={{ left: `${percent(s.start)}%`, width: `${percent(s.length)}%` }}
            >
              {s.part}{percent(s.length) > 13 && ` · ${(s.length / 100).toLocaleString(lang)}`}
            </span>
          ))}
      </div>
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
