# Phase 7.2 Controlled Clustering Experiments and Phase 8.1 Evaluation

## Scope and evidence

This report covers the offline evaluation framework and the controlled
experiments persisted for the approved Phase 6.5 representation candidates.
No anomaly labels were used for feature construction, row selection,
parameter selection, fitting, or internal metric evaluation. No PCA,
parameter optimization, FastAPI integration, frontend work, or explainability
work was performed; only the declared bounded comparison configurations were
evaluated.

The final run is
[`phase72_controlled_20261202T190652Z`](../storage/artifacts/clustering_hdfs_v1/phase72_controlled_20261202T190652Z/).
Its manifest records 140 completed experiments and three resource-gated
skips, with no algorithm/configuration failures. The 139 shared-subset runs
include 136 distinct parameter/seed configurations and three exact-repeat
checks. One additional full-reference K-Means run completed. The two earlier
timestamped, resource-constrained attempt roots were retained and are not
included in this comparison.

## Inputs and comparison design

The run used the four Phase 6.5 candidates at 100 SVD components. Their
original feature-space dimensions and Phase 5.4 structured-block weights
are recorded for provenance; clustering itself consumed the persisted
100-dimensional dense float32 scores.

| Representation | Original feature shape / nonzeros | Existing categorical / numeric weight | SVD input to clustering |
|---|---:|---|---:|
| TF-IDF reference | 300,000 × 14,068 / 5,118,864 | — / — | 300,000 × 100 |
| TF-IDF + categorical | 300,000 × 14,109 / 6,318,864 | 0.25 / — | 300,000 × 100 |
| TF-IDF + numeric | 300,000 × 14,072 / 6,318,864 | — / 0.125 | 300,000 × 100 |
| Default combined | 300,000 × 14,113 / 7,518,864 | 0.25 / 0.125 | 300,000 × 100 |

These are the existing
[`Phase 6.5 candidates`](./clustering_representation_selection.md), not new
feature variants. The input shapes and weights above come from the validated
Phase 6.5 reports; each experiment envelope records the selected 100-component
artifact path and manifest checksum.

For the cross-algorithm comparison, one deterministic sorted set of 2,000
source rows was selected from 300,000 using NumPy `default_rng(42)` without
replacement. Every algorithm and representation used those same ordered
source rows. The source-row-index SHA-256 is
`406056a7b793dabc02352eadd08b212017e51e73f3702fdc0a51afddae586283`;
the aligned source-line-map SHA-256 is
`87f9ed065deda8f6e3632dd00eb9f76d21deec1192919f97f2a825da9f13c990`.
Each shared fit matrix was 2,000 × 100 float32 (800,000 input bytes).

The declared grids were:

| Algorithm | Shared-subset settings |
|---|---|
| K-Means | `k={2,5,8}`, seeds `{42,43}`; other settings use engine defaults |
| MiniBatch K-Means | `k={2,5,8}`, seeds `{42,43}`; other settings use engine defaults |
| DBSCAN | Euclidean/cosine; `min_samples={5,10}`; epsilon at reference-subset 90th/95th-percentile k-distances |
| Agglomerative | Ward/Euclidean and average/cosine; `k={2,5,8}` |
| HDBSCAN | Euclidean/cosine; `min_cluster_size={5,20}`; `min_samples={5,10}` |

DBSCAN epsilon values were calibrated using only the TF-IDF reference
representation and the selected 2,000 rows, then held constant across
representations:

| Metric | `min_samples` | 90th percentile epsilon | 95th percentile epsilon |
|---|---:|---:|---:|
| Euclidean | 5 | 0.03192637 | 0.88532596 |
| Euclidean | 10 | 0.88409811 | 0.88708169 |
| Cosine | 5 | 0.0000119805 | 0.39242923 |
| Cosine | 10 | 0.39313859 | 0.39585155 |

These are bounded comparison settings, not tuned or recommended production
parameters. The 200-component representation was not included: Phase 6.5
deferred it for this initial candidate set because its extra dense storage
was not justified by clustering evidence.

## Shared-subset results

The table summarizes each representation/algorithm over its declared
configurations. It shows the median and `[minimum, maximum]` across
configurations for each internal metric, noise percentage, and fit time.
Exact-repeat duplicates are counted once in these summaries; they remain
separately persisted and are reported under reproducibility. For
DBSCAN/HDBSCAN, internal metrics exclude noise rows, so their scores are
conditional on the non-noise population for that configuration.

| Representation | Algorithm | Configs | Clusters | Noise % median [range] | Silhouette median [range] | Davies–Bouldin median [range] | Calinski–Harabasz median [range] | Fit seconds median [max] |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| TF-IDF reference | K-Means | 6 | 2–8 | 0 [0, 0] | 0.5843 [0.2372, 0.7381] | 1.062 [0.8654, 2.208] | 672.5 [385.0, 1,067] | 0.109 [0.194] |
| TF-IDF reference | MiniBatch K-Means | 6 | 2–8 | 0 [0, 0] | 0.5843 [0.2372, 0.7490] | 1.077 [0.8654, 2.208] | 672.5 [385.0, 1,003] | 0.140 [0.203] |
| TF-IDF reference | DBSCAN | 8 | 10–37 | 6.75 [4.95, 10.20] | 0.9048 [0.7059, 0.9994] | 0.6984 [0.01543, 0.8283] | 1,742 [278.6, 1.259e7] | 0.104 [0.128] |
| TF-IDF reference | Agglomerative | 6 | 2–8 | 0 [0, 0] | 0.2971 [0.1848, 0.7382] | 1.355 [0.8640, 2.296] | 362.7 [186.2, 1,065] | 0.269 [0.304] |
| TF-IDF reference | HDBSCAN | 8 | 13–43 | 3.55 [0.30, 13.40] | 0.8815 [0.8617, 0.9894] | 0.6978 [0.1442, 0.7412] | 1,730 [1,653, 2.657e4] | 0.418 [0.560] |
| TF-IDF + categorical | K-Means | 6 | 2–8 | 0 [0, 0] | 0.5594 [0.2432, 0.7466] | 1.075 [0.9411, 1.728] | 683.4 [381.8, 1,221] | 0.100 [0.149] |
| TF-IDF + categorical | MiniBatch K-Means | 6 | 2–8 | 0 [0, 0] | 0.5873 [0.2294, 0.7466] | 1.070 [0.8736, 2.347] | 715.3 [354.5, 1,221] | 0.104 [0.144] |
| TF-IDF + categorical | DBSCAN | 8 | 10–37 | 4.85 [0.35, 11.70] | 0.8731 [0.7043, 1.000] | 0.6351 [0.001854, 0.8219] | 2,126 [276.2, 3.069e9] | 0.112 [0.123] |
| TF-IDF + categorical | Agglomerative | 6 | 2–8 | 0 [0, 0] | 0.4699 [0.1878, 0.7445] | 1.142 [0.8661, 1.776] | 459.8 [206.5, 1,213] | 0.170 [0.288] |
| TF-IDF + categorical | HDBSCAN | 8 | 13–43 | 2.65 [0.25, 12.80] | 0.8929 [0.8765, 0.9923] | 0.6051 [0.1213, 0.6390] | 2,074 [1,987, 1.313e5] | 0.399 [0.544] |
| TF-IDF + numeric | K-Means | 6 | 2–8 | 0 [0, 0] | 0.6011 [0.2393, 0.7318] | 1.039 [0.8728, 2.202] | 717.9 [395.1, 1,121] | 0.098 [0.149] |
| TF-IDF + numeric | MiniBatch K-Means | 6 | 2–8 | 0 [0, 0] | 0.5772 [0.2393, 0.7480] | 1.119 [0.9499, 2.175] | 690.9 [395.1, 1,112] | 0.099 [0.158] |
| TF-IDF + numeric | DBSCAN | 8 | 10–37 | 6.325 [0.45, 16.25] | 0.8638 [0.7085, 0.9923] | 0.6737 [0.009540, 0.7849] | 1,917 [254.5, 3.763e6] | 0.104 [0.127] |
| TF-IDF + numeric | Agglomerative | 6 | 2–8 | 0 [0, 0] | 0.4446 [0.2297, 0.7316] | 1.168 [0.8723, 2.208] | 457.6 [362.6, 1,116] | 0.273 [0.300] |
| TF-IDF + numeric | HDBSCAN | 8 | 33–77 | 5.75 [3.00, 7.55] | 0.8562 [0.8394, 0.9805] | 0.5902 [0.1740, 0.5970] | 643.9 [588.6, 2.703e4] | 0.363 [0.493] |
| Default combined | K-Means | 6 | 2–8 | 0 [0, 0] | 0.5496 [0.2548, 0.7513] | 1.205 [0.8963, 1.696] | 690.8 [447.2, 1,286] | 0.095 [0.147] |
| Default combined | MiniBatch K-Means | 6 | 2–8 | 0 [0, 0] | 0.5581 [0.2375, 0.7513] | 1.177 [0.8963, 2.246] | 689.6 [379.5, 1,286] | 0.096 [0.153] |
| Default combined | DBSCAN | 8 | 10–37 | 6.325 [0.35, 16.25] | 0.8040 [0.7476, 0.9935] | 0.6626 [0.007899, 0.7664] | 1,554 [324.9, 6.064e6] | 0.099 [0.128] |
| Default combined | Agglomerative | 6 | 2–8 | 0 [0, 0] | 0.5405 [0.2334, 0.7495] | 1.017 [0.8547, 2.138] | 598.0 [348.0, 1,271] | 0.223 [0.304] |
| Default combined | HDBSCAN | 8 | 32–77 | 4.475 [2.40, 7.70] | 0.8702 [0.8387, 0.9790] | 0.5311 [0.1560, 0.5353] | 804.8 [629.2, 3.442e4] | 0.348 [0.477] |

Every completed shared-subset configuration produced all three metric
values. Noise label `-1` was excluded from silhouette, Davies–Bouldin,
Calinski–Harabasz, and cluster-size statistics; noise ratio uses the full
2,000 fitted rows as its denominator. The exact metric sample positions and
per-metric sample counts are persisted with each run.

Across all shared runs, K-Means and MiniBatch K-Means produced 2–8 clusters
with no noise; their smallest cluster per run ranged from 95 to 966 records.
Agglomerative produced 2–8 clusters, with smallest clusters from 2 to 658.
DBSCAN produced 10–37 non-noise clusters, with the smallest cluster from 5
to 30 and largest from 311 to 713; its noise ratio ranged from 0.35% to
16.25%. HDBSCAN produced 13–77 clusters, with smallest clusters from 5 to
27 and largest from 120 to 314; its noise ratio ranged from 0.25% to 13.4%.
Many small clusters and extreme Calinski–Harabasz maxima are observations
about these configurations, not evidence that the fragmentation is useful.

| Algorithm | Minimum cluster size across runs | Maximum cluster size across runs | Median average non-noise cluster size |
|---|---:|---:|---:|
| K-Means | 95–962 | 314–1,702 | 400.0 |
| MiniBatch K-Means | 95–966 | 314–1,440 | 400.0 |
| DBSCAN | 5–30 | 311–713 | 157.4 |
| Agglomerative | 2–658 | 312–1,771 | 400.0 |
| HDBSCAN | 5–27 | 120–314 | 58.8 |

## Separate full-reference result

One full-population K-Means run completed on the TF-IDF reference
representation (300,000 × 100, `k=8`, seed 42). It is not compared with the
2,000-row scores above. The fit took 27.635 seconds and produced eight
clusters (minimum 20,146, maximum 46,777, average 37,500). The deterministic
internal-metric sample contained 1,000 non-noise rows: silhouette 0.7201,
Davies–Bouldin 1.0286, and Calinski–Harabasz 527.47. This is one fit only;
it provides no full-population seed-stability evidence.

The full-reference K-Means seed-43 run and both full-reference MiniBatch
K-Means runs were recorded as resource skips. At preflight, available
physical memory (about 654–657 MiB) was below the estimated work plus
reserve (about 740 MiB). They are not algorithm failures. No full-scale
DBSCAN, Agglomerative, or HDBSCAN run was attempted.

## Storage, runtime, and resource limits

The four full SVD score arrays are existing Phase 6 artifacts and were not
copied into experiment folders. The selected shared input is 800,000 bytes
per fit. Each shared run persists 16,128-byte label and source-line arrays;
the model file medians/ranges were: K-Means 3,620 B (1,903–4,916), MiniBatch
K-Means 3,884 B (2,101–5,301), DBSCAN 159,934 B (71,301–268,313),
Agglomerative 9,294 B (8,183–9,908), and HDBSCAN 261,870 B
(260,104–442,369). The completed full K-Means model was 131,736 bytes; its
label and source-line arrays were 2,400,128 bytes each. The final run root,
including selection and manifests, occupies 34,779,643 bytes.

Across representations, median shared fit time / maximum shared fit time
was 0.098 / 0.194 seconds for K-Means, 0.101 / 0.203 for MiniBatch
K-Means, 0.103 / 0.128 for DBSCAN, 0.253 / 0.304 for Agglomerative, and
0.381 / 0.560 for HDBSCAN.

Before each run, the runner estimated input, model/output, algorithm
pairwise, and metric-sampling memory and checked available physical memory
and output-disk space. Density-based algorithms remained within the
engine's 5,000-row and 256,000,000-byte pairwise admission gates;
Agglomerative remained within its 2,000-row limit. The minimum recorded
available physical memory among completed runs was about 552 MiB. These
are admission checks, not measured peak memory or guarantees of memory
safety; peak process memory was not measured.

## Reproducibility, integrity, and isolation

- All 143 final-run experiment directories and the shared-selection
  artifact passed their manifest/integrity verifiers.
- For each of the 140 completed experiments, the persisted input matrix
  checksum was recomputed from the selected SVD rows and matched; source-line
  arrays matched the corresponding source mapping element-for-element.
- All four SVD representation manifests were revalidated. Shared row
  positions matched exactly across algorithms and representations.
- K-Means and MiniBatch K-Means seed comparisons comprise 12 pairs per
  algorithm. Their measured Adjusted Rand Index ranges were −0.084–1.000
  (K-Means; median 0.888) and 0.443–1.000 (MiniBatch; median 0.907).
  These are configuration/sample-specific observations, not generalized
  stability guarantees.
- Exact repeat pairs for the TF-IDF reference DBSCAN, Agglomerative, and
  HDBSCAN configurations produced identical labels (ARI 1.0). This checks
  same-configuration repeatability; it is not stochastic stability.
- Every experiment manifest records `anomaly_labels_used=false` and
  `source_line_numbers_used_as_model_features=false`. Source-row indices
  were used only to select and map rows, never as model features.

The
[evaluation specification](./clustering_evaluation_specification.md)
documents metric sampling, noise handling, and resource gates. The
[algorithm comparison](./clustering_algorithm_comparison.md) interprets
these observations without selecting a winner.
