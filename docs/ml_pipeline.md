# Machine Learning Pipeline

## 1. Pipeline Design

The pipeline is unsupervised. It learns only from normalized log text and derived structural features. Optional HDFS anomaly labels, if supplied later, remain in a separate evaluation store and are never passed to parsing, TF-IDF, dimensionality reduction, clustering, or hyperparameter selection.

```mermaid
flowchart TD
    R[Raw HDFS.log] --> I[Chunked ingestion]
    I --> P[HDFS v1 parsing and validation]
    P --> RS[Deterministic reservoir sample]
    P --> N[Normalization]
    N --> V[Variable masking]
    V --> T[Tokenization]
    T --> NG[N-gram extraction]
    NG --> FIT[Fit TfidfVectorizer on selected sample]
    FIT --> SAVE[Persist fitted vectorizer]
    SAVE --> TF[Transform chunks to sparse TF-IDF]
    TF --> S[Incremental PCA in dense batches]
    S --> SAVE_PCA[Persist PCA model and transformed rows]
    SAVE_PCA --> C{Clustering algorithm}
    C --> KM[K-Means]
    C --> MB[MiniBatch K-Means]
    C --> DB[DBSCAN]
    C --> AG[Agglomerative]
    C --> HB[HDBSCAN]
    KM --> X[Assignments]
    MB --> X
    DB --> X
    AG --> X
    HB --> X
    X --> V1[Validation metrics]
    X --> PE[Pattern extraction]
    PE --> E[Explainability]
    X --> AN[Noise and rare-pattern review]
    X --> TP[Temporal analysis]
```

## 2. Raw Log Ingestion

The sole supported source is the unmodified LogHub HDFS v1 file at `Data/raw/hdfs/HDFS.log`. Its path and contents are preserved. Records are streamed in configurable chunks rather than read entirely into memory. An HDFS-specific validator checks expected date, time, thread/process identifier, severity, logger/component, and message structure. Parser interfaces may be extended for future formats, but generic multi-dataset ingestion is not implemented. The ingester captures:

- source dataset and file checksum;
- original line text;
- line number;
- parsed timestamp or date fields when available;
- service/component and severity where present;
- record count and rejected-record count.

Initial experiments use deterministic reservoir sampling to select a configurable maximum of 300,000 valid HDFS records across the complete source stream, rather than taking only its first 300,000 records. The parser validates records during the scan; malformed lines are counted and reported separately and are not eligible for the sample. The algorithm uses a fixed random seed, stores each selected record's original line number and parsed timestamp, and records sample strategy, seed, source checksum, and sample size in the experiment metadata. The complete file is scanned to construct the initial sample; selected records can then be emitted in source-line order for downstream processing.

Sample-based temporal statistics describe only the selected records and must be labeled as such. Full-dataset temporal statistics require a separate full-source aggregation pass; they must not be inferred by scaling sample counts without an explicitly documented estimator.

## 3. Log Parsing

The observed HDFS v1 record layout contains date, time, thread/process identifier, severity, logger/component, and message fields. The HDFS-specific parser validates the expected fields, separates metadata from the message, and retains original text and source line number. Malformed or incomplete lines are counted and reported with bounded examples, not silently discarded. The parser interface should permit future parser implementations, but only HDFS v1 validation and parsing are in current scope.

## 4. Log Normalization

Normalization produces a stable text representation while preserving enough domain information for explanation:

- convert whitespace to one separator;
- lowercase text consistently;
- normalize IP addresses, ports, block IDs, URLs, job IDs, file paths, and numeric values;
- remove or mask timestamps and sequence fields that could create accidental identifiers;
- preserve component and severity separately as optional structured fields;
- retain original log text alongside normalized text.

## 5. Tokenization and Variable Masking

Tokenization uses stable alphanumeric and domain-aware patterns. Masking replaces volatile values with tokens such as `<IP>`, `<BLOCK_ID>`, `<JOB_ID>`, `<PATH>`, `<PORT>`, and `<NUMBER>`. Masking is applied consistently to training text and later search text.

## 6. Feature Extraction

TF-IDF is the baseline representation. Word n-grams capture short log phrases and character n-grams may support variable-heavy messages. Configurable feature limits, minimum document frequency, maximum document frequency, stop-word policy, and sublinear term frequency are stored with experiments.

Scikit-learn `TfidfVectorizer` is not incrementally trainable and does not support `partial_fit`. For the initial sample workflow:

1. Collect normalized/tokenized text for the deterministic representative reservoir sample.
2. Fit one `TfidfVectorizer` on that sample to establish vocabulary and IDF weights.
3. Persist the fitted vectorizer, its configuration, and checksum as an experiment artifact.
4. Transform each bounded chunk in the declared experiment processing scope with that same fitted vectorizer; do not refit on each chunk. For a sample-scoped experiment this is the selected sample; a broader transform scope does not imply that every clustering algorithm can process the full dataset.
5. Persist each resulting sparse matrix chunk (for example, in compressed sparse format) on disk with chunk-to-line-number mappings and artifact metadata.

The resulting matrix is logically `n_samples x n_features`, but is processed and stored in bounded chunks. Any new records for this experiment use the same fitted vectorizer.

If a future requirement demands corpus-wide IDF, use two full-source passes: first discover the vocabulary and accumulate exact document-frequency counts for all valid records using disk-backed/external aggregation (applying any configured `min_df`/`max_features` policy to those global counts); then freeze that vocabulary, derive IDF from the total valid-document count and global counts, and transform chunks in a second pass. This bounds in-memory state while preserving corpus-wide statistics. It is a distinct full-scan workflow, not incremental fitting by standard `TfidfVectorizer`.

## 7. Dimensionality Reduction

The active pipeline uses `sklearn.decomposition.IncrementalPCA`. It accepts a
CSR TF-IDF or integrated-feature matrix, preserves source-row order, and converts
only one configured batch at a time to a dense array for `partial_fit` and
`transform`; the complete sparse input is never densified. Each fit records its
component count, batch size, source-order strategy, explained variance and
cumulative explained variance, fit/transform duration, and measured process
memory. A fitted model, dense transformed representation, feature order, row
mapping, checksums, and source reference are saved under the separate,
non-overwriting `pca_hdfs_v1` artifact namespace. Legacy SVD artifacts remain
historical and are not accepted by the PCA loader.

Component count is configurable when generating persisted variants. The
experiment API exposes the available validated variants and requires the
requested count to match the selected artifact. All five supported clustering
algorithms consume the persisted PCA rows, not the original sparse TF-IDF
matrix. Explained-variance values are read from the fitted reducer; they are
never filled with defaults or estimates.

The interactive cluster plot uses a separate two-component PCA projection of
the bounded fitted sample. It uses the already computed cluster labels as-is,
returns record IDs from the persisted source-line mapping, and displays noise
label `-1` separately. Visualization coordinates do not participate in
clustering or change cluster assignments.

## 8. Clustering Algorithms

| Algorithm | Intended role |
|---|---|
| K-Means | Baseline for approximately spherical, well-separated recurring patterns. Requires chosen `k`; assess memory for the selected feature representation and data size. |
| MiniBatch K-Means | Scalable baseline for larger samples and the preferred first candidate toward full-dataset processing; still benchmark memory, runtime, and quality. |
| DBSCAN | Bounded experiments only. Neighbor search may require quadratic memory in unfavorable conditions; do not assume full-dataset suitability. |
| Agglomerative Clustering | Small representative samples only because memory and runtime can grow quadratically or worse with sample size. |
| HDBSCAN | Benchmark memory and runtime on representative samples before increasing scale; suitability depends on representation and configuration. |

K-Means is the basic comparison baseline and MiniBatch K-Means is the scalable baseline. These algorithm-specific restrictions are enforced by configured sample limits and resource checks. HDBSCAN is not mandatory. DBSCAN epsilon and minimum-sample sensitivity are tested only on bounded embeddings. Every algorithm receives a fixed seed or a documented non-deterministic component; no claim is made that every algorithm supports full-dataset processing.

## 9. Cluster Validation

Metrics are stored with cluster assignments and feature-space definitions. Cluster assignments and large distance/feature artifacts are disk-backed; PostgreSQL holds summaries and artifact references. Distances are algorithm-dependent and optional. For density-based methods, distance values are omitted unless explicitly requested, supported, and bounded; they are not fabricated from unavailable centroids.

- **Silhouette Score:** average cohesion/separation; sampled calculation for large datasets.
- **Davies-Bouldin Index:** lower values indicate better separation and compactness.
- **Calinski-Harabasz Index:** higher values generally indicate stronger separation.
- **Noise ratio:** fraction assigned noise by noise-aware algorithms.
- **Cluster stability:** agreement across bootstrap or parameter perturbations using NMI or ARI.
- **ARI:** optional external agreement metric.
- **NMI:** optional external agreement metric.

ARI and NMI are secondary evaluation tools. They may compare two unsupervised partitions or compare clustering only after processing with optional ground truth, never for feature selection or training.

Accuracy is not a primary metric because clustering does not train against a unique correct label set, cluster meanings are discovered rather than predefined, and ground-truth anomaly labels may be incomplete or biased.

## 10. Pattern Extraction

For each cluster:

- rank TF-IDF terms and n-grams;
- select representative messages closest to the cluster centroid or medoid;
- generate normalized template candidates by replacing masked variables;
- calculate cluster size and frequency;
- calculate earliest/latest occurrence and time bins;
- record component/severity distribution;
- retain source line references rather than duplicating large message bodies; store full assignments as disk-backed artifacts.

A pattern is not guaranteed to be exact; confidence and support values distinguish stable recurring templates from ambiguous candidates.

## 11. Cluster Explainability

Explanations combine feature rankings, representative records, normalized templates, cluster size, and temporal concentration. K-Means centroid distance may be used for representative selection. Density-based algorithms may use medoids or representative samples; distance is optional and is only returned when computed and persisted for that algorithm. HDBSCAN membership probability may be reported where available.

## 12. Noise and Rare-Pattern Investigation

Noise assignments and low-support clusters are isolated for review. Investigations include original records, normalized templates, temporal bursts, component concentration, and optional comparison with external anomaly labels. Nearest-cluster distance is optional and may be absent for density-based algorithms. Isolation and ranking do not imply ground-truth anomaly status.

## 13. Temporal Analysis

Aggregations are produced by configured time resolution: hourly, 12-hour, daily, or custom bins. Metrics include cluster volume, new pattern appearance, disappearance, burst size, and transition frequencies between adjacent bins. Timestamps are timezone-aware when source metadata permits. Results from the initial reservoir are labeled sample-based; full-dataset statistics require a separate full-source scan.

## 14. Reproducibility

Each experiment stores sample strategy, random seed, selected source line numbers/timestamps or a disk-backed mapping artifact, HDFS parser configuration, masking rules, tokenization settings, fitted vectorizer and vocabulary/IDF hash, n-gram configuration, Incremental PCA component count, batch size and source-row order, explained-variance metadata, algorithm parameters, package versions, source checksum, sample/full-data scope for statistics, cluster metrics, and artifact locations.
