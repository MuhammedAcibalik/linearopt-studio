import { useI18n } from "@/lib/i18n";

// Dimension lines are part of the illustration, separate from the scaled plan below.
export function ProfileVisual() {
  const { num, lang } = useI18n();
  return (
    <svg viewBox="-65 -155 1660 1255" className="w-full min-w-0" aria-hidden="true">
      <defs>
        <pattern id="dots" width="37" height="37" patternUnits="userSpaceOnUse">
          <circle cx="4" cy="4" r="2" fill="#abc2ec"/>
        </pattern>
        <radialGradient id="wash"><stop stopColor="#dbeaff"/><stop offset="1" stopColor="white"/></radialGradient>
        <radialGradient id="fade"><stop stopColor="white"/><stop offset="1" stopColor="white" stopOpacity="0"/></radialGradient>
        <mask id="edges"><rect width="1600" height="1100" fill="url(#fade)"/></mask>
      </defs>
      <rect width="1600" height="1100" fill="url(#wash)"/>
      <rect width="1600" height="1100" fill="url(#dots)" mask="url(#edges)"/>
      <image href="/profile-cut.webp" width="1536" height="1024" style={{ mixBlendMode: "multiply" }}/>
      <g fill="none" stroke="#6984ad" strokeWidth="2">
        <path d="M35 680 -25 544M297 565 236 427M748 364 686 224M1401 75 1341 -61"/>
        <path d="M-16 565 1350 -40" strokeOpacity=".8"/>
      </g>
      <g fill="#2458df">
        {[[-16,565],[245,449],[697,249],[1350,-40]].map(([cx,cy]) => <circle key={cx} cx={cx} cy={cy} r="7"/>)}
      </g>
      <g textAnchor="middle" fontSize="40" fontWeight="550" fill="#384c6e">
        <text transform="translate(98 474) rotate(-23.9)">{num(1000)} mm</text>
        <text transform="translate(455 316) rotate(-23.9)" fill="#164edb">{num(1650)} mm</text>
        <text transform="translate(1007 72) rotate(-23.9)">{num(2400)} mm</text>
      </g>
      <path d="M860 516 1000 778h430" stroke="#2458df" strokeWidth="2" fill="none"/>
      <circle cx="860" cy="516" r="18" stroke="white" strokeWidth="6" fill="#2458df"/>
      <text x="1010" y="748" fill="#164edb" fontSize="40" fontWeight="600">{lang === "tr" ? "Testere payı" : "Saw kerf"} · 3 mm</text>
    </svg>
  );
}
