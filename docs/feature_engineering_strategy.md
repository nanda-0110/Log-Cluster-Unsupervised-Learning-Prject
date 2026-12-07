# HDFS v1 Feature Engineering Strategy

## Status and Scope

This is a Phase 5.1 design document only. It defines candidate unsupervised
inputs for the existing LogHub HDFS v1 sample; it does not fit a vocabulary,
vectorize records, reduce dimensions, or cluster them. No processed-data
artifact is changed.

The strategy is based on the canonical JSONL record, the extractor and schema,
and the existing normalization, profiling, collision, and readiness evidence:

- [Canonical schema](./feature_schema.md) and [processed dataset report](./processed_dataset_report.md)
- [Feature extraction](../ml_engine/src/log_cluster/features/extraction.py)
- [Normalization specification](./normalization_specification.md)
- [Profiling report](./data_profiling_report.md)
- [Template collision analysis](./template_collision_analysis.md)
- [Dataset readiness report](./dataset_readiness_report.md)

The canonical dataset contains 300,000 records in source-line order and uses
schema version `hdfs_v1_features_v1`. Its `schema_version` field, nested groups,
and nullable fields were checked against an actual processed JSONL record.

## Current Record Fields

The dataset serializes the extractor's nested record as UTF-8 JSONL. Tuples
become arrays; optional scalar values can be `null`; endpoint and numeric
attribute collections are arrays.

| Group | Fields actually present | Candidate use |
|---|---|---|
| Schema | `schema_version` | Validation/compatibility metadata only. |
| Source | `source.line_number`, `source.raw_line` | Traceability only; never model inputs. |
| Parsed | `parsed.date_token`, `parsed.time_token`, `parsed.timestamp_text`, `parsed.integer_field`, `parsed.severity`, `parsed.logger`, `parsed.block_ids` | Severity/logger are categorical candidates. Other values are retained metadata unless explicitly selected below. |
| Text | `text.original_message`, `text.cleaned_message`, `text.normalized_message` | `normalized_message` is the proposed text input. Original and cleaned views are retained for audit, not duplicated into the baseline. |
| Categorical | `categorical.event_category`, `categorical.operation_name`, `categorical.responder_token` | Event category and logger/severity are candidates; operation and responder values require ablation or domain review. |
| Numeric | `numeric.message_character_length`, `numeric.whitespace_token_count`, `numeric.block_id_count`, `numeric.ip_endpoint_count`, `numeric.numeric_attributes` | Candidate numeric block only; include selectively and scale/weight it separately. |
| Optional | `optional.ip_endpoints[]`: `address`, `port`, `context_label`, `leading_slash`, `raw_token` | Preserve for analysis. Raw endpoint values are not baseline inputs. |

Each `numeric.numeric_attributes[]` entry has `name`, integer `value`,
string `raw_value`, optional `unit`, and `context`. Current recognized names
are `size_value`, `block_file_offset_old`, `block_file_offset_new`,
`meta_file_offset`, and `timeout_remaining`. The extractor assigns no unit to
size or offset values. Endpoint address and port values are strings; port,
context label, `operation_name`, and `responder_token` can be null.

## Separation of Model Inputs and Traceability

The model matrix is a derived view, not a replacement for the canonical
record. Keep every original JSONL record and a stable row-to-source-line map
alongside the feature artifacts. Preserve repeated rows; do not deduplicate
before fitting or transforming.

| Field or field group | Decision | Reason |
|---|---|---|
| `text.normalized_message` | Include in text-only baseline | Conservative normalized text masks recognized block IDs, IPv4 values/valid attached ports, and strict job IDs while retaining operation words, paths, filenames, statuses, exceptions, and generic numbers. |
| `parsed.severity` | Candidate categorical input | INFO/WARN is low cardinality (290,263 / 9,737), but may cause clusters to separate by severity rather than event text. |
| `parsed.logger` | Candidate categorical input | Nine observed components; useful context, but strongly correlated with message families and can dominate if unweighted. |
| `categorical.event_category` | Candidate categorical input | Explicitly recognized from message structure. It is a heuristic derived from text, not ground truth, and can duplicate words already in TF-IDF. |
| `categorical.operation_name` | Separate ablation, not added by default with event category | Often overlaps both `event_category` and literal operation text. Adding both may count one distinction multiple times. |
| `numeric.message_character_length`, `numeric.whitespace_token_count` | Candidate numeric ablation | Length can reflect message family but the two measurements are correlated; compare individually and together. |
| `numeric.block_id_count` | Candidate numeric ablation only | It is an occurrence count, not an identifier. In the sample every record has one ID except 37,574 records with two, so its variability is limited. |
| `numeric.ip_endpoint_count` | Candidate numeric ablation only | It counts IPv4 tokens, not distinct hosts. It may act as a proxy for message form and can duplicate text/category information. |
| `numeric.numeric_attributes` | Preserve; selectively test after context review | `size_value` occurs 92,529 times, while each offset field occurs twice and `timeout_remaining` occurs four times. Units and operational semantics are incomplete; do not concatenate all values as raw numbers. |
| `optional.ip_endpoints[].address`, `.port`, `.raw_token` | Exclude raw values from baseline | High-cardinality node/connection values can dominate similarity. Retain them as strings for traceability and later role-aware analysis. |
| `optional.ip_endpoints[].context_label` | Possible later low-cardinality ablation | Role labels such as `src`, `dest`, `local`, and `remote` may help, but are already present in message text and are not uniformly recognized. |
| `parsed.block_ids` | Exclude raw IDs from baseline | IDs are high-cardinality entity/linkage values, not event text. Retain as strings for joins and diagnostics; do not one-hot encode or treat as numeric magnitudes. |
| Date/time tokens and `timestamp_text` | Metadata only | Do not convert a `YYMMDD HHMMSS` token into an arbitrary number. Century and timezone are unknown. Any later time feature needs a separately reviewed temporal design. |
| `parsed.integer_field` | Metadata only | Its meaning is unverified; preserve it as a string. |
| `source.line_number`, `source.raw_line` | Traceability only | Line order/provenance is not an event property. Raw lines reintroduce identifiers and duplicate every parsed field. |
| `text.original_message`, `text.cleaned_message` | Retain, but do not append to baseline | Using them with normalized text would count the same message twice and reintroduce values intentionally masked in the derived view. |
| Anomaly labels | Exclude completely | They are not fields in the canonical schema and must not enter vocabulary fitting, feature selection, tuning, or evaluation. |

### High-Cardinality and Semantic Guardrails

The current normalizer masks block IDs, recognized IPv4 endpoints and valid
attached ports, and strict job IDs. It deliberately does not replace all
paths or numbers. In particular, task/part path components remain in
`normalized_message`; the T07 analysis found 11,860 distinct normalized
outputs among 15,529 allocation records because those components were
preserved. Their relevance is not settled. Measure their token frequencies
and influence before deciding on context-specific treatment. Do not mask
paths, sizes, offsets, responder values, or timeouts globally.

The collision investigation found that path replacement would erase
`current`/`subdirN` storage distinctions and the T07 `job.xml`, `job.jar`, and
`job.split` artifact distinction. It also found that generic number replacement
would erase size, offset, responder, and timeout information. Keep these
differences available in the source and derived feature views; investigate
their influence through controlled ablations rather than assuming they are
noise.

The separated raw block-ID, IP-address, and port fields are not vectorizer
inputs. `min_df=2` is only a singleton-token guard, not a guarantee against
all high-cardinality text. Before accepting a fitted vocabulary, inspect
document frequencies and neighbor contributions for residual task/part path
tokens and numeric values. If a context-specific token is shown to dominate,
test a separately versioned tokenizer that handles only that reviewed
context; retain the original value and compare clusters with and without that
token rule. Do not silently strip all path components or numeric tokens.

## Candidate Representations

All candidates use the same 300,000 input rows, row order, text preprocessing,
and evaluation protocol. No candidate is assumed to produce better clusters
just because it has more columns.

| Candidate | Inputs | Advantages | Risks and controls |
|---|---|---|---|
| **1. Normalized-message TF-IDF only** | `text.normalized_message` | Clear, sparse baseline; preserves literal operation/status/exception terms and contextual numeric/path tokens while suppressing selected high-cardinality IDs. | Residual task/part IDs and literal numeric values can create rare terms. Template-level normalization may still merge distinctions. Compare min-DF and tokenizer variants and inspect nearest neighbors and exemplars. |
| **2. TF-IDF + selected categorical features** | Candidate 1 plus separately encoded severity, logger, and/or event category; test operation as an alternative/ablation. | Can add component and event context that is difficult to represent through lexical tokens alone. | Logger/category may dominate or duplicate message words. Event categories are heuristic; rare categories can receive disproportionate weight. Use separate sparse blocks, explicit block weights, and one-field-at-a-time ablations. |
| **3. TF-IDF + categorical + selected numeric features** | Candidate 2 plus selected counts/measurements such as message length, token count, block-ID count, or endpoint count. Consider contextual numeric attributes only after semantics are confirmed. | May capture message shape or a justified measurement not fully represented by text. | Scaling can overwhelm text; length/count fields are correlated; some fields are nearly constant or extremely sparse. The size unit is unspecified; offsets/timeouts have too few observations for stable scaling in this sample. Add one numeric field at a time and compare against candidate 2. |

For candidates 2 and 3, encode categorical and numeric groups as separate
sparse blocks and scale their contribution explicitly before row
normalization. Do not let a larger number of encoded columns implicitly
increase a field group's weight. Operation/category overlap and logger/message
overlap must be measured by ablation. A one-hot value is not automatically
meaningful merely because it is available.

## Recommended Baseline Configuration

Use **candidate 1: normalized-message TF-IDF only** as the first later-phase
reference. It gives a reproducible text baseline without promoting
unvalidated metadata into event semantics. The following are proposed initial
settings for an experiment on the existing sample; they are not fitted or
validated in Phase 5.1.

| `TfidfVectorizer` setting | Proposed baseline | Rationale and caveat |
|---|---|---|
| Input | `text.normalized_message` | Keeps the original and cleaned views out of the model input while retaining them in the processed dataset. |
| `analyzer` | `"word"` | HDFS messages are short phrase-like records with meaningful operation and status words. |
| `lowercase` | `True` | Merges case-only variants while preserving the words themselves. Compare case-sensitive behavior if observed cases encode a real distinction. |
| `token_pattern` | `r"(?u)\b\w+\b"` | Keeps one-character responder values such as `0`, `1`, and `2`, which the default two-character minimum would omit. This also keeps single-character words and numeric tokens; inspect the resulting vocabulary. |
| `ngram_range` | `(1, 2)` | Unigrams capture operation/error terms; bigrams retain local phrases such as `connection reset`, `does not`, and `size 67108864`. Compare `(1, 1)` to measure the value and cost of phrases. |
| `stop_words` | `None` | Generic stop-word lists can remove negation, status, and short operational words. Any future removal should be an explicit, reviewed ablation. |
| `min_df` | `2` documents | Filters only terms appearing in one sample record at this starting setting, limiting the influence of singleton tokens. This may remove a genuinely rare error or path distinction; compare `min_df=1` and `min_df=5` before selecting a setting. |
| `max_df` | `1.0` | Applies no high-document-frequency cutoff initially; common words can still be downweighted by IDF, and words like `block`, `size`, and negation may be meaningful. Compare a lower threshold only after reviewing the terms it removes. |
| `max_features` | `None` initially | No corpus vocabulary inventory or resource budget has been established. Measure vocabulary size and fit working-set requirements before setting an explicit cap; do not choose an arbitrary truncation limit. |
| `binary` | `False` | Retains term frequency. Short messages usually have few repeats; compare binary counts if repetition produces measurable distortion. |
| `sublinear_tf` | `False` initially | Keeps ordinary term frequency as the transparent reference. Compare logarithmic TF if repeated tokens are shown to over-weight a message. |
| `use_idf` | `True` | Downweights corpus-common terms relative to discriminative terms. |
| `smooth_idf` | `True` | Uses smoothed document frequency for stable finite IDF values, including terms near the configured frequency boundary. |
| `norm` | `"l2"` | Normalizes document vectors so cosine similarity is the natural comparison for unequal message lengths. |
| `dtype` | `numpy.float32` candidate | Suitable to evaluate for sparse storage; compare output similarities and neighbor rankings with float64 before fixing the choice. No memory reduction is claimed or measured here. |

The custom token pattern retains numeric strings instead of replacing all
numbers. With `(1, 2)`, terms such as `size` and its value can form a
context-bearing bigram. `min_df=2` can remove a singleton numeric value, but
does not classify it as meaningless; compare that setting with `min_df=1` and
review the rare-template evidence. Lowercasing and punctuation splitting
should also be checked against operation and exception exemplars before
freezing the configuration.

### Fit, Persist, and Transform

1. Verify and identify the deterministic 300,000-record sample by its sample
   checksum, source-line hash, schema version, and Algorithm R seed 42.
2. Fit one `TfidfVectorizer` on the sample's normalized messages using the
   frozen configuration. Ordinary scikit-learn `TfidfVectorizer` has no
   `partial_fit`; do not describe or use it as incrementally trainable.
3. Benchmark the initial `fit` working set before execution. Scikit-learn may
   materialize a sample count matrix during fitting; streaming input alone
   does not guarantee bounded peak memory.
4. Persist the fitted vectorizer, exact vocabulary-to-column mapping, IDF
   weights, configuration, library/runtime versions, schema version, input
   checksums, and a checksum of the persisted artifacts.
5. For later batches, call `transform` with that exact fitted vectorizer.
   Keep its vocabulary and IDF fixed. Unseen terms will not acquire columns;
   track out-of-vocabulary rates and decide explicitly when a new version is
   warranted. Do not silently refit per batch.
6. Store outputs as sparse CSR shards on disk, along with deterministic row
   ranges and the corresponding source line numbers. Keep matrices out of
   PostgreSQL and preserve duplicate sample rows.

### If Corpus-Wide IDF Is Required Later

The sample-fitted IDF is sample-based and may differ from full-corpus IDF.
If exact corpus-wide statistics become a requirement, design a separate
offline workflow: stream every document in a document-frequency pass, use
bounded/external aggregation to determine document frequencies and the
approved vocabulary, finalize the IDF formula once, then transform chunks
with that fixed mapping and weights. Alternatively, a complete offline fit
may be considered only if its resource needs are measured and acceptable.
This is not `partial_fit`; standard `TfidfVectorizer` does not incrementally
update vocabulary or IDF.

## Reproducibility and Evaluation

Record, at minimum: processed dataset SHA-256 and schema version; sample
checksum, selected-line hash, row order and seed; every vectorizer parameter;
tokenizer implementation/version; Python, scikit-learn, NumPy and SciPy
versions; vocabulary and IDF checksums; dtype; sparse shard checksums; and
row-to-source-line mapping checksums. Re-running the same configuration over
the same ordered input should reproduce vocabulary indices, IDF values, and
sparse data hashes.

Evaluate candidates without anomaly labels:

- Compare cluster-size balance, unassigned/noise fraction where applicable,
  cosine-based separation, and stability under controlled resampling and
  initialization.
- Review cluster exemplars and nearest neighbors for distinct operations,
  exception/status terms, severity/logger context, and path/filename
  distinctions from T05/T07.
- Measure whether one categorical or numeric block dominates similarities;
  include text-only and one-block-at-a-time ablations.
- Track sparse shape, vocabulary size, nonzero count, fit/transform duration,
  and measured peak memory in the implementation phase. No such resource
  measurements are claimed by this strategy.
- Do not treat the older 32 broad profiling templates as the exact vocabulary
  or current normalized-message count. The conservative normalizer produced
  17,399 distinct exact normalized strings on the sample; templates and
  TF-IDF terms are different units.

## Later-Phase Experiments

1. **Tokenization:** custom one-character-aware token pattern versus the
   scikit-learn default; inspect treatment of `0`/`1`/`2`, placeholders,
   dotted logger/operation words, and file extensions.
2. **N-grams:** unigrams versus unigrams+bigrams; inspect phrase cohesion for
   error, status, and operation text.
3. **Document frequency:** `min_df` 1, 2, and 5; `max_df` 1.0 and a reviewed
   lower cutoff. Audit removed terms, especially rare error terms and
   task/part path values.
4. **Vocabulary capacity:** uncapped vocabulary versus a cap selected only
   after vocabulary and resource measurements; compare retained terms and
   downstream stability.
5. **TF and precision:** sublinear TF on/off, binary on/off, and float32
   versus float64 similarity/neighbor consistency.
6. **Categorical ablations:** severity, logger, and event category separately;
   operation instead of event category; then carefully weighted combinations.
7. **Numeric ablations:** character length, token count, block count, and
   endpoint count individually. Test size values only after confirming units
   and transformation; do not use the two offset and four timeout observations
   as stable numeric inputs without additional evidence.
8. **Residual path identifiers:** compare the current preserved task/part
   tokens with a separately versioned, context-specific representation only
   after confirming their semantics. Continue to retain the original path.
9. **Fit strategy:** benchmark sample fitting and later chunk transforms;
   if corpus-wide IDF is required, prototype the separate full-corpus
   document-frequency strategy and compare it with the sample-fitted vectorizer.

## Unsupported Assumptions and Unresolved Questions

- The sample is deterministic and broad, but it does not guarantee coverage
  of all full-dataset or future HDFS v1 terms.
- The `size_value` field has no confirmed unit in the schema. `integer_field`
  and `responder_token` semantics also remain unresolved.
- Task/part path values and T05 storage subdirectories may encode useful
  workload or storage context; neither is proven to be noise.
- Event categories are message-pattern heuristics, not independent labels.
- No vocabulary size, fit peak memory, sparse-matrix size, or cluster quality
  has been measured in Phase 5.1.
- Candidate categorical weights, numeric transforms, and any vocabulary cap
  must be selected by later controlled experiments, not by assumption.

**Phase boundary:** strategy only. Do not begin vocabulary fitting or
vectorization until Phase 5.2 is approved.
