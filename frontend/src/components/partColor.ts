// A stable code color across demand entry and all pages of a cutting plan.
// The code and dimensions remain authoritative when two colors coincide.
export const partColors = ["#c6bcfb", "#8be1e9", "#94beff", "#ffda98", "#b5dbe9", "#ffc9d6", "#c7e5b1"];

export function partColor(code: string) {
  let hash = 0;
  for (const char of code) hash = (hash * 33 + char.charCodeAt(0)) >>> 0;
  return partColors[hash % partColors.length];
}
