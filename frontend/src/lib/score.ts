const logit = (p: number) => {
  const clipped = Math.min(Math.max(p, 1e-12), 1 - 1e-7);
  return Math.log(clipped / (1 - clipped));
};

/**
 * Turns the model's raw output into a 0 to 100 score where the cut-off sits at 50.
 * The raw cut-off is tiny (about 0.0001), so the raw number would always read as 0.
 * The order of scores never changes, and only flagged results reach 50.
 */
export function displayScore(probability: number, threshold: number): number {
  const score = Math.round(
    100 / (1 + Math.exp((logit(threshold) - logit(probability)) / 3)),
  );
  return probability >= threshold ? Math.max(score, 50) : Math.min(score, 49);
}
