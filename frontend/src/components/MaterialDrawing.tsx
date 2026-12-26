import { partColors } from "./partColor";
import { useId } from "react";
import { useI18n } from "@/lib/i18n";

const length = 6000;
const start = 49;
const span = 432;
const scale = (value: number) => value / length * span;
const ticks = [0, 1500, 3000, 4500, length];
export const rows = [[2100, 1650, 1800, 450], [1850, 1950, 1650, 550], [1350, 1800, 1600, 1250], [2400, 1350, 1800, 450]];
const colors = [partColors[2], partColors[1], partColors[0]];

export default function MaterialDrawing({ selected }: { selected: number }) {
  const { lang, num } = useI18n();
  const tr = lang === "tr";
  const id = useId();
  const end = start + span;
  return (
    <figure className="material-drawing" aria-labelledby={id + "-caption"} aria-describedby={id + "-description"}>
      <span id={id + "-description"} hidden>{tr
        ? "6.000 mm referans stok üzerinde dört temsili kesim deseni. Ölçüler milimetredir."
        : "Four illustrative cutting patterns on 6,000 mm reference stock. Dimensions are in millimetres."}</span>
      <svg viewBox="0 0 520 235" aria-hidden="true">
        <defs>
          <pattern id={id + "-grid"} width="18" height="18" patternUnits="userSpaceOnUse">
            <path d="M18 0H0V18" fill="none" stroke="#9DB1C1" strokeOpacity=".10" strokeWidth=".65" />
          </pattern>
          <pattern id={id + "-hatch"} width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <rect width="6" height="6" fill="#21c08e" fillOpacity=".28" />
            <path d="M0 0V6" stroke="#43af8d" strokeWidth="1.4" strokeOpacity=".8" />
          </pattern>
        </defs>
        <rect x={start} y="33" width={span} height="170" fill={`url(#${id}-grid)`} />
        <g fill="none" stroke="#8DA8BB" strokeWidth=".85">
          <path d={`M${start} 22H${end}M${start} 16V28M${end} 16V28`} />
          <path d={`M${start} 22V203M${end} 22V203`} strokeDasharray="3 5" strokeOpacity=".7" />
          {ticks.slice(1, -1).map(tick => <path key={tick} d={`M${start + scale(tick)} 32V203`} strokeDasharray="2 5" strokeOpacity=".38" />)}
        </g>
        <text x={start + span / 2} y="13" textAnchor="middle" fill="#456080" fontSize="10" letterSpacing="1.2">
          {num(length)} mm / {tr ? "REFERANS BOY" : "REFERENCE LENGTH"}
        </text>
        {rows.map((parts, i) => {
          let x = start;
          const y = 43 + i * 41;
          return <g key={y} data-drawing-row={i + 1} opacity={i === selected ? 1 : .82}>
            <text x="34" y={y + 15} textAnchor="end" fontSize="11" fill="#425778">0{i + 1}</text>
            <rect x={start} y={y} width={span} height="25" fill="none" stroke={i === selected ? "#1853df" : "#9BB1C3"} strokeWidth={i === selected ? 3 : 1} />
            {parts.map((value, j) => {
              const left = x;
              const width = scale(value);
              x += width;
              const rest = j === parts.length - 1;
              return <g key={left}>
                <rect x={left + .5} y={y + .5} width={width - 1} height="24" fill={rest ? `url(#${id}-hatch)` : colors[j]} />
                {!rest && <text x={left + width / 2} y={y + 16} textAnchor="middle" fill="#18354C" fontSize="12" fontWeight="600">{num(value)}</text>}
              </g>;
            })}
          </g>;
        })}
        <path d={`M${start} 203H${end}`} stroke="#91AABC" strokeWidth=".9" />
        {ticks.map(tick => <g key={tick} data-drawing-tick={tick} transform={`translate(${start + scale(tick)} 0)`}>
          <path d="M0 199v9" stroke="#91AABC" strokeWidth=".9" />
          <text y="221" textAnchor="middle" fontSize="9" fill="#425778">{num(tick)}</text>
        </g>)}
      </svg>
      <figcaption className="flex justify-between gap-2 text-xs text-muted-foreground"><span id={id + "-caption"}>{tr ? "Temsili kesim geometrisi" : "Illustrative cutting geometry"}</span> <span>{tr ? "Ölçü / mm" : "Units / mm"}</span></figcaption>
    </figure>
  );
}
