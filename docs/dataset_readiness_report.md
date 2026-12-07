# HDFS v1 Dataset Readiness Report

## 1. Executive Summary

Phase 3 data-readiness work is complete for the LogHub HDFS v1 dataset. The
recorded sampling metadata, existing sample, profiling artifacts, and quality
artifacts agree on the requested counts and hashes. The 300,000-record sample
is suitable to enter controlled Phase 4 preprocessing, provided the original
messages and source line numbers remain available and normalized templates are
not treated as verified event classes before review.

**Decision: GO WITH CONDITIONS for Phase 4 preprocessing on the existing
sample.** This is not approval to use the 26 potentially over-normalized
templates as trusted ML features, to infer timestamp century/timezone, or to
deduplicate repeated events. This report consolidates existing evidence; it
does not regenerate the sample or prior reports.

## 2. Dataset Source and Sample Overview

| Property | Verified value |
|---|---:|
| Dataset | LogHub HDFS v1 only |
| Source path recorded in metadata | `Data/raw/hdfs/HDFS.log` |
| Source size recorded at sampling | 1,577,982,906 bytes |
| Source SHA-256 recorded at sampling | `0783096174d7832c618337f9609e06e04abd86ddd7089b3c12b407e63bfebc52` |
| Physical lines processed by sampler | 11,175,629 |
| Valid source records reported by sampler | 11,175,629 |
| Malformed / blank source records | 0 / 0 |
| Selected sample records | 300,000 |
| Sample file size | 130,046,838 bytes |
| Sample SHA-256 | `a70f15f42bc91cc82c2d530421795ec60d6058659c3dd9f82fead823863ac624` |
| Selected line-number SHA-256 | `fa79741135d4b25e2c10b0cb139ea4a7e535950b483e1a436559f75056554b1e` |

The sample's recorded line numbers span from 51 to 11,175,627, consistent with
selection across the source rather than taking only its initial records. A
streaming verification of the existing JSONL sample reproduced its byte
checksum, record count, and selected-line-number checksum. The profiling and
quality summaries independently report the same sample checksum and 300,000
records.

## 3. Sampling Methodology and Reproducibility

The sampling metadata records Algorithm R, requested and selected size 300,000,
seed 42, and Python 3.12.10. The sampler reports 11,175,629 physical lines,
11,175,629 valid records, and no malformed or blank records. Its JSONL output
retains parsed fields, the original raw line, and the original 1-based physical
line number; selected records are emitted in source-line order.

Both reproducibility hashes were verified against the existing sample:

- Sample content SHA-256: `a70f15f42bc91cc82c2d530421795ec60d6058659c3dd9f82fead823863ac624`
- Selected source line numbers SHA-256:
  `fa79741135d4b25e2c10b0cb139ea4a7e535950b483e1a436559f75056554b1e`

The metadata also records the source size and source SHA-256 from the sampling
run. The source file was not reopened for this consolidation, so its recorded
checksum was not independently recomputed. Reproducibility is tied to identical
source bytes, configuration, seed, and runtime; a new sampling run was
intentionally not performed.

## 4. Exploratory Profiling Highlights

All statistics below describe the 300,000-record sample, not the complete
source:

- **Severity:** INFO 290,263 (96.754333%); WARN 9,737 (3.245667%).
- **Loggers:** 9 distinct. The leading components are `dfs.FSNamesystem`
  (99,260), `dfs.DataNode$PacketResponder` (91,514), and
  `dfs.DataNode$DataXceiver` (67,791).
- **Messages:** 299,339 distinct exact message strings.
- **Normalized patterns:** 32 templates. The profiling CSV contains 30 exact
  message rows and all 32 normalized-template rows.
- **Template frequency:** 10 frequent templates cover 298,844 records; 22
  rare templates cover 1,156 records. The documented rare threshold is at most
  300 occurrences.
- **Timestamps:** all 300,000 sample timestamps parsed; bounds are
  `081109 203523` through `081111 111613`. Sample-based day/hour/minute bucket
  counts are 3 / 40 / 2,278.
- **Block IDs:** 337,574 occurrences across 233,185 distinct IDs; all 300,000
  records contain at least one extracted block ID.

The values were checked against `profile_summary.json`, the profiling CSV
outputs, and `block_id_summary.json`; they also agree with the profiling
Markdown report. No full-source temporal distribution is inferred from this
uniform sample.

## 5. Data-Quality Findings

- Every parser-schema field in the sample has zero missing, null, empty,
  whitespace-only, and type-mismatched values. An empty message is allowed by
  the parser but none occurred in the sample.
- The audit found 2 exact raw-line duplicate groups (2 excess records) and 2
  parsed-content duplicate groups (2 excess records). Parsed-content identity
  excludes provenance and raw-line formatting. Records were not removed.
- All 300,000 timestamps passed structural and calendar/clock checks. In source
  line order there were 0 out-of-order, 224,559 equal, and 75,440 increasing
  adjacent valid-timestamp comparisons.
- The lexical block-ID check found 337,574 valid-looking occurrences, 233,185
  distinct IDs, and no malformed-looking tokens.
- All 300,000 stored raw lines reparsed successfully. Stored message fields
  agreed with reparsing, and selected source line numbers were strictly
  increasing in the emitted sample and matched the metadata hash.
- Of 32 normalized templates, 26 contain multiple distinct original messages
  and were flagged as potential over-normalization. These flags are review
  indicators, not proof that event meanings were merged.

## 6. Cross-Phase Consistency Verification

| Check | Result |
|---|---|
| Source byte size in dataset profile and sampling metadata | 1,577,982,906; matches |
| Sampling physical-line count and malformed report | 11,175,629; matches |
| Sampling valid-record count and malformed report | 11,175,629; matches |
| Selected size and seed | 300,000 and 42; matches |
| Algorithm | Algorithm R; matches |
| Sample byte size and SHA-256 | 130,046,838 bytes and recorded SHA-256; verified |
| Selected line-number SHA-256 | Matches sampling metadata |
| Malformed and blank counts | 0 and 0; matches |
| Severity, logger, exact-message, template, and block-ID counts | Match profiling JSON/CSV and quality JSON |
| Potential template-collision count | 26; matches quality summary/report |
| Temporal CSV totals | 300,000 records in each day/hour/minute aggregation; bucket counts match profile summary |

No discrepancy was found in the requested values. The source hash is an
at-sampling recorded value rather than a newly computed hash; recomputing it
would require rescanning the original file, which was explicitly excluded.

## 7. Readiness Assessment

| Area | Assessment | Evidence and qualification |
|---|---|---|
| Source integrity | **PASS WITH LIMITATIONS** | Source size and SHA-256 are recorded in sampling metadata, and the earlier bounded inspection documented stable source metadata. The original source was not re-read or re-hashed during this consolidation. |
| Sampling reproducibility | **PASS WITH LIMITATIONS** | Algorithm R, seed, runtime, sample checksum, and line-number checksum are recorded and verified. A new full-source sampling run was not performed. |
| Parser reliability | **PASS WITH LIMITATIONS** | Sampler metadata reports all 11,175,629 source lines as valid; all 300,000 sample raw lines round-trip. Format assumptions originate from bounded inspection, and source-wide parser results are taken from the recorded sampling run. |
| Field completeness | **PASS WITH LIMITATIONS** | All fields are complete and correctly typed in the sample; this does not independently audit every source record. |
| Timestamp validity | **PASS WITH LIMITATIONS** | All sample timestamps pass format/calendar/clock checks. Century and timezone remain unknown, so timestamps are retained as source tokens. |
| Duplicate-record handling | **PASS WITH LIMITATIONS** | Duplicate groups are measured and preserved. The audit covers the sample, and repeated events may be legitimate. |
| Block-ID extraction | **PASS WITH LIMITATIONS** | Sample IDs match a lexical `blk_` plus optional-minus-and-digits rule. This is not an authoritative HDFS grammar validation. |
| Message-template normalization | **NEEDS INVESTIGATION** | 26 of 32 templates have multiple distinct original messages and were flagged for possible semantic collisions. |
| Data format and storage suitability | **PASS WITH LIMITATIONS** | The 130 MB JSONL sample preserves raw lines and provenance; profiling/quality summaries are JSON/CSV. Sparse feature artifacts have not yet been produced and should remain disk-backed. |

## 8. Known Limitations and Risks

1. Profile and quality statistics are sample-based; rare source patterns may
   have been omitted by uniform sampling.
2. The recorded source checksum is not independently revalidated here to avoid
   rereading the 1.47 GiB source.
3. `YYMMDD HHMMSS` does not specify a century or timezone. Lexical token order
   is not proof of absolute chronology.
4. The third integer field's semantics remain unverified and should remain a
   string.
5. Block-ID validation is lexical; the HDFS-specific authoritative grammar was
   not established.
6. The 26 potential template collisions require domain review before normalized
   templates are treated as reliable event labels or ML features.
7. Duplicate log entries can represent legitimate repeated events and must not
   be removed automatically.
8. No anomaly labels were used in sampling, profiling, or this quality audit.

## 9. Phase 4 Preprocessing Recommendations

### Confirmed constraints and decisions

- Preserve the existing sample, every original message, and each original
  source line number.
- Retain severity, logger, separate timestamp tokens, timestamp text, and the
  third integer field without assigning it unverified semantics.
- Keep block IDs as strings.
- Preserve repeated records; do not automatically deduplicate.
- Keep anomaly labels isolated from all unsupervised preprocessing and feature
  inputs.
- Do not infer a timestamp century or timezone.
- Keep raw HDFS logs and large feature matrices out of SQLite.

### Recommendations and gates requiring follow-up

- Review representative original messages for all 26 flagged templates in
  `template_collision_report.csv` before relying on normalized templates as
  ML features. Preserve exact messages regardless of that review.
- For TF-IDF, fit vocabulary and IDF on a deterministic representative sample,
  persist the fitted vectorizer, and transform later chunks with that fixed
  vectorizer. Store sparse matrices as disk-backed artifacts. If corpus-wide
  IDF is later required, design a separate full-dataset statistics strategy;
  do not treat standard `TfidfVectorizer` as incrementally trainable.
- Keep temporal summaries explicitly marked as sample-based unless computed
  from a separate full-source aggregation.
- Confirm timestamp and integer-field semantics from authoritative dataset
  documentation before adding derived interpretations.

## 10. Final Go/No-Go Decision

**GO WITH CONDITIONS** to begin Phase 4 preprocessing against the existing
sample. The sample checksum and line-number hash are verified; the selected
records are complete, parse consistently, and retain provenance; and the
cross-phase counts agree.

Before normalized templates are used as model features, investigate the 26
flagged collision groups. During preprocessing, retain raw text and source-line
traceability, preserve duplicates, isolate labels, treat timestamps as
unresolved tokens, and keep future sparse features disk-backed. This is a
readiness decision only; Phase 4 work has not started.

## Evidence Artifacts

- [Dataset profile](./dataset_profile.md)
- [Sampling strategy](./sampling_strategy.md)
- [Profiling report](./data_profiling_report.md)
- [Data-quality report](./data_quality_report.md)
- [Sampling metadata](../storage/processed/hdfs_v1/hdfs_v1_reservoir_300000_seed_42.metadata.json)
- [Malformed-record report](../storage/processed/hdfs_v1/hdfs_v1_reservoir_300000_seed_42.malformed.json)
- [JSONL sample](../storage/processed/hdfs_v1/hdfs_v1_reservoir_300000_seed_42.jsonl)
- [Profiling summary](../storage/processed/hdfs_v1/profiling/profile_summary.json)
- [Severity distribution](../storage/processed/hdfs_v1/profiling/severity_distribution.csv)
- [Logger distribution](../storage/processed/hdfs_v1/profiling/logger_distribution.csv)
- [Message patterns](../storage/processed/hdfs_v1/profiling/top_message_patterns.csv)
- [Temporal distribution](../storage/processed/hdfs_v1/profiling/temporal_distribution.csv)
- [Block-ID summary](../storage/processed/hdfs_v1/profiling/block_id_summary.json)
- [Data-quality summary](../storage/processed/hdfs_v1/quality/data_quality_summary.json)
- [Template collision report](../storage/processed/hdfs_v1/quality/template_collision_report.csv)
