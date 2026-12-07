# Phase 6.3 SVD Component Comparison

## Comparison summary

All five configurations use the same validated TF-IDF-only CSR input,
ordered feature names, source rows, random seed, and randomized-SVD
parameters. Results below are taken from the persisted experiment
metadata. The full per-component variance arrays and artifact checksums are
preserved separately in each
[`component_experiments`](../storage/artifacts/svd_hdfs_v1/component_experiments/)
directory.

| Components | Cumulative explained-variance ratio | Fit seconds | Transform seconds | Dense score storage | Saved NPY | Saved model |
|---:|---:|---:|---:|---:|---:|---:|
| 50 | 0.9097993682 | 4.7388 | 0.0647 | 60 MB | 60,000,128 bytes | 1,295,921 bytes |
| 100 | 0.9581464803 | 13.2258 | 0.0985 | 120 MB | 120,000,128 bytes | 2,745,979 bytes |
| 200 | 0.9605912876 | 29.3227 | 0.2061 | 240 MB | 240,000,128 bytes | 5,953,583 bytes |
| 300 | 0.9628325490 | 45.2268 | 0.3224 | 360 MB | 360,000,128 bytes | 9,204,344 bytes |
| 500 | 0.9664927301 | 78.6869 | 0.5229 | 600 MB | 600,000,128 bytes | 15,977,382 bytes |

Scores are dense `float32`. Output size follows `rows × components × 4`
bytes; it does not include runtime workspaces. Peak process memory was not
reliably measured, so these storage values must not be interpreted as total
memory requirements.

## Explained-variance and cost trade-offs

- The 50-component run captures 90.98% cumulative explained variance at
  60 MB of score storage. The 100-component run reaches 95.81% at twice the
  score storage and takes longer to fit.
- Moving from 100 to 200 components increases cumulative ratio by about
  0.24 percentage points in these independent fits, while doubling output
  storage from 120 MB to 240 MB.
- Moving from 200 to 300 increases it by about 0.22 percentage points, at
  120 MB additional score storage. Moving from 300 to 500 increases it by
  about 0.37 percentage points, at 240 MB additional score storage.
- These differences compare independently fitted component counts. They
  are not asserted to be nested component prefixes, and the variance
  increments are not a downstream quality metric.
- Fit duration and model artifact size increase with component count in
  these runs. Transform duration also increases, but remains separate from
  fit timing in the measurements.

The Phase 6.3 100-component run reproduced the Phase 6.2 output hash and
variance arrays exactly. The fit duration was 13.2258 seconds in Phase 6.3
versus 12.7713 seconds for the Phase 6.2 fit; the transform durations were
0.0985 and 0.1051 seconds respectively. These small timing differences are
run measurements, not a performance regression or improvement claim.

## Component-count interpretation

All configurations crossed 80% cumulative explained variance at component
9 and 90% at component 42. Additional components increased the cumulative
ratio, with smaller increments at higher counts in this comparison. The
500-component result has the largest measured cumulative ratio, but it is
also the largest and slowest output; it is **not** automatically the
preferred representation.

The 50-component option has the lowest storage and fit cost among these
runs; 100 components add a substantial variance increase relative to 50.
The 200-, 300-, and 500-component options provide successively smaller
observed cumulative-ratio gains relative to their extra storage and runtime.
This is a resource/variance comparison only. No component count is selected
as best, and no claim about clustering quality is supported because
clustering has not been run.

## Integrity and scope

All experiment outputs are in separate directories and passed
`verify_svd_artifact_directory()`. Repeated fits reproduced each score hash
and variance array. The Phase 6.2 model/output and Phase 5.3/5.4 artifacts
remain intact; source-line ordering and the processed dataset hash were
verified unchanged.

The 500-component fit proceeded after a resource preflight reported
5,222,879,232 bytes available RAM and 459,930,726,400 bytes free disk. Its
600,000,000-byte score array is only the output allocation; peak working
memory was not measured. This experiment does not establish process-level
memory safety.

No PCA, clustering, clustering-parameter tuning, Phase 6.4 work, or
anomaly-label evaluation was performed.
