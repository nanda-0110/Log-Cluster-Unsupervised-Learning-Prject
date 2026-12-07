# Final Offline Algorithm Recommendation

## Decision

There is **no evidence-based universal winner** from the current offline
experiments. The shared comparison is bounded to 2,000 rows, covers a
finite configuration grid, and has configuration-dependent cluster counts,
noise populations, and internal metric samples. One full-reference K-Means
fit is not a cross-algorithm comparison and has no full-population seed
repeat. Peak process memory was not measured.

## Practical candidates

| Role | Candidate | Evidence and constraints |
|---|---|---|
| Required reference baseline | K-Means on TF-IDF-only, 100 components | A `k=8`, seed-42 fit completed on the 300,000-row processed dataset. It is the only full-reference result; it does not establish full-scale stability or superiority. |
| Scalable comparison candidate | MiniBatch K-Means | Shared-subset runtime and seed-pair behavior were similar to K-Means in this run. Full-reference MiniBatch runs were resource-skipped, so scale behavior remains unverified. |
| Bounded density exploration | DBSCAN and HDBSCAN | They expose noise and smaller groups on the shared subset, but metrics exclude noise and cluster fragmentation varies by configuration. Keep within the existing sample and pairwise-resource gates. |
| Small-sample structural comparator | Agglomerative | Useful only as a bounded comparator under the existing 2,000-row safeguard; computational limits make it unsuitable as a full-population default. |

For representation comparisons, retain the Phase 6.5 TF-IDF-only baseline
and the selected categorical, numeric, and default combined ablations.
Current evidence does not justify dropping any of these or using every
variant for every future algorithm.

## Conditions for any later choice

Before selecting a production configuration, define label-free questions
about cluster usefulness, representative quality, and operational review.
Compare the same source population and report noise-excluded metric
populations explicitly. Include repeated seeds or samples where supported,
review cluster-size distributions and explanations, and measure resource
use on the target environment. Do not rank candidates by silhouette,
cluster count, or noise ratio alone.

No accuracy, anomaly-detection quality, or anomaly-label relationship is
claimed. No parameter tuning, new clustering grid, backend integration, or
Phase 9 work is included in this recommendation.
