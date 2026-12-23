// A stable code color across demand entry and all pages of a cutting plan.
// The code and dimensions remain authoritative when two colors coincide.
const colors = ["#d5c6ff", "#97e0f1", "#a6c6ff", "#ffda98", "#d3c7fb", "#ffc9d6", "#c7e5b1"];

export function partColor(code: string) {
  let hash = 0;
  for (const char of code) hash = (hash * 33 + char.charCodeAt(0)) >>> 0;
  return colors[hash % colors.length];
}
