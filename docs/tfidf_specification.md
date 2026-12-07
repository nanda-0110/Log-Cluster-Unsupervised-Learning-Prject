# Phase 5.3 TF-IDF Specification

## Scope

This phase creates a text-only sparse TF-IDF representation for the canonical
LogHub HDFS v1 processed dataset. It uses only
`text.normalized_message`; anomaly labels, source lines, raw messages, parsed
fields, and extracted categories are not model inputs. The processed JSONL
file is read-only and remains unchanged. This work does not perform
dimensionality reduction or clustering.

The implementation is
[`vectorization.py`](../ml_engine/src/log_cluster/features/vectorization.py).
It reuses the project tokenizer
[`tokenize_normalized_message`](../ml_engine/src/log_cluster/features/tokenization.py)
through `TfidfVectorizer(tokenizer=..., analyzer="word")`. Scikit-learn's
preprocessor and lowercasing are disabled, and `token_pattern=None` prevents
an additional regular-expression tokenization pass. The callable returns the
project's already normalized tokens, including placeholders such as
`<BLOCK_ID>`, `<IP>`, and `<PORT>`. Scikit-learn creates configured n-grams
from those tokens.

## Input Identity and Fit Scope

The default input is
[`processed_dataset.jsonl`](../storage/processed/hdfs_v1/final/processed_dataset.jsonl).
Before accepting a fit, the implementation checks the processed metadata's
dataset checksum, 300,000-row count, `hdfs_v1_features_v1` schema, source
sample identity, Algorithm R seed 42, and selected source-line-number hash.
While streaming each JSONL row it also validates message/schema fields,
strictly increasing source line numbers, the row count, dataset checksum, and
source-line-number checksum. It checks the dataset checksum again after fit.
No labels or other columns are read for vectorization.

The vocabulary and inverse-document-frequency weights are fit once over all
300,000 rows, in the canonical input order. This is the deterministic initial
sample, not the complete 11,175,629-record HDFS v1 corpus. Repeated rows remain
repeated documents. `TfidfVectorizer` has no `partial_fit`: future data must be
transformed with the persisted fitted vectorizer. Unseen terms remain
out-of-vocabulary until an explicitly versioned refit is approved.

## Frozen Reference Configuration

The reference configuration is explicit in the `TfidfConfig` defaults and
recorded in the artifact metadata:

| Parameter | Value |
|---|---|
| Analyzer | `word` |
| Tokenizer | `tokenize_normalized_message` |
| Preprocessor / token pattern | `None` / `None` |
| Lowercase | `False` (the tokenizer case-folds ordinary tokens and uppercases placeholders) |
| N-gram range | `(1, 2)` |
| `min_df` | `2` documents |
| `max_df` | `1.0` |
| `max_features` | `None` |
| Stop words | `None` |
| Term frequency | Raw counts (`binary=False`, `sublinear_tf=False`) |
| IDF | Enabled and smoothed |
| Row normalization | L2 |
| Matrix dtype | `float32` |
| Matrix format | SciPy CSR |

This is a reference for downstream comparison, not a claim of optimal
clustering behavior. `min_df=2` filters sample singletons while the bigrams
retain short local phrases. The experiment report records the cost of these
choices and a capped-vocabulary comparison. No setting is selected from
vocabulary size alone.

## Artifact Layout and Integrity

The fitted reference artifacts are stored under
[`storage/artifacts/tfidf_hdfs_v1/`](../storage/artifacts/tfidf_hdfs_v1/):

| File | Contents |
|---|---|
| `vectorizer.joblib` | Fitted `TfidfVectorizer`, including vocabulary and IDF weights. |
| `vocabulary.json` | Token-to-column mapping. |
| `feature_names.json` | Feature names in exact matrix-column order. |
| `tfidf_matrix.npz` | Compressed SciPy CSR matrix; never materialized as a dense array. |
| `source_line_numbers.npy` | One-dimensional row-to-source-line mapping, loaded with pickle disabled. |
| `metadata.json` | Input/sample identity, schema, tokenizer and runtime versions, exact parameters, matrix dimensions/storage/density, and stable content hashes. |
| `artifact_manifest.json` | SHA-256 checksums for every other persisted artifact. |

The matrix content hash covers its format/version, shape, and CSR
`indptr`/`indices`/`data` arrays. Vocabulary and feature names use canonical
JSON hashing; the source-line mapping has its own array hash, while the
selected source-line-number stream hash is retained separately in the input
identity. `verify_artifact_directory()` checks artifact checksums, CSR format,
matrix hash and dimensions, vectorizer/vocabulary/feature-name alignment, and
the row-to-source-line mapping.

`joblib` artifacts are pickle-based and must only be loaded from a trusted,
integrity-checked location. The exact Python, scikit-learn, NumPy, and SciPy
versions are recorded because serialized estimators and floating-point
results are library-version dependent.

## Resource and Determinism Guarantees

- Dataset records are decoded one at a time; the complete text corpus is not
  accumulated as a Python list.
- The vectorizer's output and persisted matrix stay sparse CSR. There is no
  dense conversion in the implementation.
- Experiments are fitted sequentially and their temporary matrix/vectorizer
  artifacts are removed after metrics are collected.
- `float32` is fixed for sparse values; feature and row ordering follow the
  fitted vocabulary indices and source-line order.
- Fit results are compared through canonical vocabulary and CSR-content
  hashes. Execution time is reported; peak memory is omitted because no
  reliable process-peak measurement was available.

The fitted artifact directory is created only if it does not already exist;
this avoids silently replacing an earlier model. A different destination is
required for a new fit/version.
