import type { BoundsInfo, JobResult, ObjectiveKey } from "@/types/api";

// Internal proofs minimize the negated remnant objective. Display physical bounds.
export function displayBounds(bounds: BoundsInfo | null | undefined): BoundsInfo | null {
  if (bounds?.normalization === "minimization_key" && bounds.objective === "reusable_remnant") {
    return { ...bounds, lower: -bounds.upper, upper: -bounds.lower };
  }
  return bounds ?? null;
}

export const exactValue = (value: unknown): value is number => Number.isSafeInteger(value);

type Bound = { key: ObjectiveKey; plan: number; value: number; gap: number; prefix?: number[]; ratio?: number };
const maximum = (key: ObjectiveKey) => key === "reusable_remnant";
const normalized = (key: ObjectiveKey, value: number) => maximum(key) ? -value : value;

export function proofView(result: JobResult, financial: boolean) {
  const source = result.objective_vector ?? [];
  const keys = result.objectives ?? [];
  const canShow = (key: ObjectiveKey) => key !== "material_cost" || financial;
  const currency = result.kpis?.currency;
  const priced = currency && /^[A-Z]{3}$/.test(currency) &&
    (result.kpis?.pricing_status == null || result.kpis.pricing_status === "complete");
  const rows = source.map(({ key, value, restricted }) => ({
    key, value: canShow(key) && !restricted && (key !== "material_cost" || priced) ? value : undefined,
    restricted: restricted || !canShow(key),
  }));
  const c = result.certification;
  const current = c?.version === "lo-certifier/1.0" || c?.version === "lo-certifier/1.1";
  const declared = c?.levels_proven;
  const levels = current && exactValue(declared) ? declared : 0;
  let inconsistent = (current && (keys.length !== source.length || new Set(keys).size !== keys.length ||
    !exactValue(declared) || levels < 0 || levels > keys.length ||
    source.some((row, index) => row.key !== keys[index] || row.proven !== (index < levels)) ||
    c.guarantee !== (levels === 0 ? "unproven" : levels === keys.length ? "independent_global" : "independent_prefix"))) ||
    (result.status === "GLOBAL_OPTIMAL" && (!current || !levels || levels !== keys.length));
  const byKey = new Map(rows.map((row) => [row.key, row.value]));
  if (current && rows.some(({ key, value }) => {
    const checked = result.verification?.objective_values?.[key];
    return value != null && (!exactValue(value) || value < 0 || checked != null && value !== checked);
  })) inconsistent = true;

  const bounds: Bound[] = [];
  const add = (key: ObjectiveKey, value: number, prefix?: number[]) => {
    const plan = byKey.get(key);
    if (!canShow(key) || plan == null) return;
    const gap = normalized(key, plan) - normalized(key, value);
    if (!exactValue(plan) || !exactValue(value) || plan < 0 || value < 0 || !exactValue(gap) || gap < 0) {
      inconsistent = true;
      return;
    }
    const ratio = !maximum(key) && plan > 0 ? gap / plan : undefined;
    bounds.push({ key, plan, value, gap, prefix, ratio });
  };

  if (current && !inconsistent) {
    const primary = displayBounds(result.bounds);
    if (primary && canShow(primary.objective) && byKey.get(primary.objective) != null) {
      const isMax = maximum(primary.objective);
      if (primary.objective !== keys[0] ||
        (primary.normalization != null && primary.normalization !== "minimization_key") ||
        (isMax ? primary.lower : primary.upper) !== byKey.get(primary.objective)) inconsistent = true;
      else add(primary.objective, isMax ? primary.upper : primary.lower);
    }
    for (const key of keys) {
      const value = result.certified_bounds?.[key];
      if (value != null && key !== primary?.objective) add(key, normalized(key, value));
    }
    for (const { objective, lower, prefix } of c.conditional_bounds ?? []) {
      if (!Array.isArray(prefix)) {
        inconsistent = true;
        continue;
      }
      const preceding = keys.slice(0, prefix.length);
      if (!canShow(objective) || preceding.some((key) => !canShow(key))) continue;
      // A redacted or unavailable preceding value cannot establish the condition.
      if (preceding.some((key) => byKey.get(key) == null)) continue;
      if (!prefix.length || prefix.length > levels || keys[prefix.length] !== objective ||
        preceding.some((key, i) => {
          const value = byKey.get(key);
          return !exactValue(value) || prefix[i] !== normalized(key, value);
        })) {
        inconsistent = true;
      } else add(objective, normalized(objective, lower), prefix);
    }
  }
  // A bound on the proven face supersedes a weaker unconditional one
  // for the same objective. Validate both before choosing what to show.
  const effective = bounds.filter(bound => bound.prefix || !bounds.some(other =>
    other.prefix && other.key === bound.key && other.gap <= bound.gap));
  return { rows, levels: inconsistent ? 0 : levels, inconsistent, bounds: inconsistent ? [] : effective };
}
