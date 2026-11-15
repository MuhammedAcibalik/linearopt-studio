import { useI18n, type Lang } from "@/lib/i18n";
import type { CuttingPatternData, SegmentKind } from "@/types/api";

const FILL: Record<SegmentKind, string> = {
  part: "#2563EB",
  kerf: "#0F172A",
  head_trim: "#94A3B8",
  tail_trim: "#94A3B8",
  remnant: "#059669",
  scrap: "#DC2626",
};

const KIND_LABEL: Record<Lang, Record<SegmentKind, string>> = {
  tr: {
    part: "Parça",
    kerf: "Kerf",
    head_trim: "Baş trim",
    tail_trim: "Son trim",
    remnant: "Artık",
    scrap: "Fire",
  },
  en: {
    part: "Part",
    kerf: "Kerf",
    head_trim: "Head trim",
    tail_trim: "End trim",
    remnant: "Remnant",
    scrap: "Scrap",
  },
};

const LEGEND_KINDS: readonly SegmentKind[] = ["part", "kerf", "head_trim", "remnant", "scrap"];

export const Legend = () => {
  const { lang } = useI18n();
  return (
    <div className="flex flex-wrap gap-4 text-xs text-[#475569]" data-testid="cutting-legend">
      {LEGEND_KINDS.map((k) => (
        <span key={k} className="inline-flex items-center gap-1.5">
          <span
            className="inline-block h-3 w-4 rounded-sm"
            style={{ background: FILL[k], opacity: k === "part" ? 0.85 : 1 }}
          />
          {KIND_LABEL[lang][k]}
          {k === "head_trim" ? ` / ${KIND_LABEL[lang].tail_trim}` : ""}
        </span>
      ))}
    </div>
  );
};

export interface CuttingBarProps {
  pattern: Pick<CuttingPatternData, "id" | "stock_length" | "segments">;
  zoom?: number;
}

export const CuttingBar = ({ pattern, zoom = 1 }: CuttingBarProps) => {
  const { lang, mm } = useI18n();
  const L = pattern.stock_length;
  const H = 44;

  return (
    <div
      className="overflow-x-auto rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-2"
      data-testid={`cutting-bar-${pattern.id}`}
    >
      <svg
        viewBox={`0 0 ${L} ${H}`}
        preserveAspectRatio="none"
        style={{ width: `${zoom * 100}%`, minWidth: "100%", height: H, display: "block" }}
      >
        {pattern.segments.map((s, i) => {
          const minW = s.kind === "kerf" ? Math.max(s.length, L / 1500) : s.length;
          return (
            <rect
              key={i}
              x={s.start}
              y={s.kind === "kerf" ? 0 : 4}
              width={minW}
              height={s.kind === "kerf" ? H : H - 8}
              fill={FILL[s.kind]}
              fillOpacity={s.kind === "part" ? (i % 4 === 0 ? 0.9 : 0.75) : s.kind === "scrap" ? 0.35 : 1}
              stroke={s.kind === "part" ? "#FFFFFF" : "none"}
              strokeWidth={1}
              vectorEffect="non-scaling-stroke"
            >
              <title>
                {`${KIND_LABEL[lang][s.kind]}${s.part ? ` ${s.part}` : ""} · ${mm(s.length)} @ ${mm(s.start)}`}
              </title>
            </rect>
          );
        })}
      </svg>
      <div
        className="relative mt-1 h-4 text-[10px] text-[#475569]"
        style={{ width: `${zoom * 100}%`, minWidth: "100%" }}
      >
        {pattern.segments
          .filter((s) => s.kind === "part" && s.length / L > 0.06)
          .map((s, i) => (
            <span
              key={i}
              className="tnum absolute truncate text-center"
              style={{ left: `${(s.start / L) * 100}%`, width: `${(s.length / L) * 100}%` }}
            >
              {s.part} · {(s.length / 100).toLocaleString(lang === "tr" ? "tr-TR" : "en-US")}
            </span>
          ))}
      </div>
    </div>
  );
};
