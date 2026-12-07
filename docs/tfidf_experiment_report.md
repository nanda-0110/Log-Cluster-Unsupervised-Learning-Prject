# Phase 5.3 TF-IDF Experiment Report

## Summary

Eight controlled fits were run sequentially on all 300,000 records in the
canonical HDFS v1 processed dataset. They used only `text.normalized_message`
and the existing `hdfs_v1_tokenizer_v1` tokenizer; no anomaly labels or
processed-data modifications were involved. Each configuration was released
before the next was fitted. A 10,000-feature cap was included as a bounded
vocabulary comparison; no cap was selected as the reference because the
uncapped sparse output remained small on disk.

The retained reference is `(1, 2)` n-grams, `min_df=2`, `max_df=1.0`, and no
feature cap. This follows the documented feature strategy: preserve local
phrases while excluding sample-singleton terms and retaining common words.
It is a vectorization reference, **not** a demonstrated best clustering
configuration. No clustering quality, anomaly labels, or downstream outcomes
were used to select it.

## Sample and Reproducibility

| Input fact | Value |
|---|---|
| Dataset | LogHub HDFS v1 canonical processed JSONL |
| Processed rows / schema | 300,000 / `hdfs_v1_features_v1` |
| Processed dataset SHA-256 | `d5e6e7e8bcee85631a9a183b6b2d18ea4e62eec3ea784da6ac46dacdfbe1cb3f` |
| Initial sample SHA-256 | `a70f15f42bc91cc82c2d530421795ec60d6058659c3dd9f82fead823863ac624` |
| Sampling | Algorithm R, seed 42 |
| Selected source-line-number SHA-256 | `fa79741135d4b25e2c10b0cb139ea4a7e535950b483e1a436559f75056554b1e` |
| Tokenizer | `hdfs_v1_tokenizer_v1` |
| Runtime | Python 3.12.10, scikit-learn 1.9.1, NumPy 2.5.5, SciPy 1.18.1 |

Two independent refits of the retained configuration produced identical
vocabulary SHA-256
`39fc3f1a1348f51bc6c1316c88517c7d16f97824fa0bc15c77caf59742ad346f` and
CSR content SHA-256
`62304957f4390da8d4e439bb30df01cc3a40d7fd6d6b46e5d64f77cb55a6b85e`.
The persisted fit produced those same hashes. Its artifact manifest, sparse
matrix, vectorizer, vocabulary, features, and source-line mapping passed
integrity and alignment validation. The processed dataset SHA-256 remained
unchanged.

## Controlled Configurations

All rows use the same source records, input ordering, tokenizer, float32
values, smoothed IDF, L2 normalization, and raw term frequency. Fit time
covers one streaming `fit_transform` pass including JSONL validation. Density
is `nnz / (rows * columns)`; sparsity is `100 * (1 - density)`. CSR storage
is the uncompressed in-memory `data + indices + indptr` byte count. The NPZ
size is the compressed sparse matrix artifact size; vectorizer size uses
joblib compression level 3.

| Experiment | N-grams | `min_df` | `max_df` | `max_features` | Vocabulary / columns | Rows | Nonzeros | Density | Sparsity % | CSR bytes | Compressed matrix bytes | Vectorizer bytes | Fit seconds |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A. Unigrams | 1 | 1 | 1.00 | None | 19,183 | 300,000 | 2,675,787 | 0.000464958 | 99.953504 | 22,606,300 | 1,315,100 | 134,701 | 5.5131 |
| B. Unigrams + bigrams | 1-2 | 1 | 1.00 | None | 53,066 | 300,000 | 5,157,862 | 0.000323990 | 99.967601 | 42,462,900 | 1,833,502 | 393,083 | 7.2150 |
| C. Unigrams, singleton filter | 1 | 2 | 1.00 | None | 5,522 | 300,000 | 2,662,126 | 0.001606982 | 99.839302 | 22,497,012 | 1,270,411 | 39,008 | 5.8501 |
| C. Unigrams, stricter filter | 1 | 5 | 1.00 | None | 1,936 | 300,000 | 2,653,811 | 0.004569234 | 99.543077 | 22,430,492 | 1,193,714 | 13,148 | 5.7630 |
| D. Unigrams, common-term cutoff | 1 | 1 | 0.90 | None | 19,181 | 300,000 | 2,088,697 | 0.000362980 | 99.963702 | 17,909,580 | 1,210,900 | 134,670 | 6.2368 |
| D. Unigrams, common-term cutoff | 1 | 1 | 0.98 | None | 19,182 | 300,000 | 2,375,787 | 0.000412850 | 99.958715 | 20,206,300 | 1,255,877 | 134,663 | 5.8721 |
| E. Capped unigrams | 1 | 1 | 1.00 | 10,000 | 10,000 | 300,000 | 2,666,604 | 0.000888868 | 99.911113 | 22,532,836 | 1,285,407 | 76,404 | 6.3043 |
| Retained reference | 1-2 | 2 | 1.00 | None | 14,068 | 300,000 | 5,118,864 | 0.001212886 | 99.878711 | 42,150,916 | 1,695,187 | 104,208 | 7.4035 |

The reference density before rounding is `0.0012128859823713391`; its sparsity
is `99.87871140176287%`. The persisted fit took 7.0612 seconds. It contains
5,118,864 nonzero values in a `(300,000, 14,068)` CSR matrix.

## Interpretation

- Adding bigrams to the unfiltered unigram fit increased vocabulary from
  19,183 to 53,066, nonzeros from 2.68M to 5.16M, and CSR storage from 22.61
  MB to 42.46 MB. The new features retain local phrases, but the experiment
  alone does not demonstrate improved clustering.
- `min_df=2` reduced unigram vocabulary from 19,183 to 5,522 and the
  vectorizer artifact from about 135 KB to 39 KB. CSR storage decreased only
  slightly because the removed singleton terms contributed few stored
  entries. `min_df=5` further reduced vocabulary to 1,936, but removes more
  rare message distinctions; no clustering evidence here establishes that
  this is beneficial.
- `max_df=0.90` removed the two observed unigrams above the cutoff,
  `<BLOCK_ID>` and `block`. `max_df=0.98` removed only `<BLOCK_ID>`. These
  cutoffs reduce stored nonzeros, but can remove semantically distinct terms;
  the reference therefore keeps `max_df=1.0`.
- A cap of 10,000 cut the unigram column count by about 48%, but CSR storage
  changed by less than 0.4% and compressed matrix size by about 2.3%. The cap
  therefore provides little matrix-storage benefit for this sample and was
  not selected.
- Peak memory was not reported: a reliable process-peak measurement was not
  available. Fits were run sequentially rather than holding multiple
  configurations in memory.

## Persisted Reference Artifacts

Generated files are under
[`storage/artifacts/tfidf_hdfs_v1/`](../storage/artifacts/tfidf_hdfs_v1/).
The matrix is stored as a compressed CSR NPZ (1,695,187 bytes); its CSR arrays
occupy 42,150,916 bytes. The fitted vectorizer occupies 104,208 bytes.
Metadata records the full input identity, parameters, versions, matrix
dimensions/density/storage, feature and vocabulary hashes, and row mapping.
`artifact_manifest.json` verifies all persisted artifact files except itself.

Scikit-learn does not provide `partial_fit` for this vectorizer. The persisted
model is intended for `transform()` on future batches with its fixed
vocabulary and IDF; no refit or Phase 5.4 work is included here.
