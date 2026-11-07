// Internal proofs minimize the negated remnant objective. Display physical bounds.
export function displayBounds(bounds) {
  if (!bounds) return null;
  if (bounds.normalization === "minimization_key" && bounds.objective === "reusable_remnant") {
    return { ...bounds, lower: -bounds.upper, upper: -bounds.lower };
  }
  return bounds;
}
