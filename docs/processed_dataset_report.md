# Phase 4.5 Processed Dataset Report

## Executive Summary

The canonical processed dataset was generated from the existing 300,000-record
HDFS v1 reservoir sample only. Parsing, normalization, and feature extraction
were reused without rewriting the sample or opening the original `HDFS.log`.
All validation checks passed. The dataset is streaming UTF-8 JSONL because no
Parquet engine (`pyarrow` or `fastparquet`) was available in the existing
ML-engine environment; no dependencies were installed.

## Artifacts

| Artifact | Location | Size | SHA-256 |
|---|---|---:|---|
| Canonical processed dataset | [`processed_dataset.jsonl`](../storage/processed/hdfs_v1/final/processed_dataset.jsonl) | 352,057,828 bytes | `d5e6e7e8bcee85631a9a183b6b2d18ea4e62eec3ea784da6ac46dacdfbe1cb3f` |
| Dataset metadata | [`processed_dataset_metadata.json`](../storage/processed/hdfs_v1/final/processed_dataset_metadata.json) | 2,125 bytes | `1eba9a69fe74be05ce5a015ddba8a7277b5ef9ae5de0a7c79e1dfa20e881b126` |
| Validation results | [`processed_dataset_validation.json`](../storage/processed/hdfs_v1/final/processed_dataset_validation.json) | 2,427 bytes | `b337994233b6a34c5f838e7c56e86f614b9119047a3e96f5cc7024fa613fb7f0` |

Format is one compact JSON object per UTF-8 line, with sorted keys and a
trailing newline per record. The nested keys and optional-value behavior are
specified in [`feature_schema.md`](./feature_schema.md). The dataset preserves
duplicate records; it does not deduplicate or use anomaly labels.

## Source Sample Identity

| Property | Value |
|---|---|
| Sample path | `storage/processed/hdfs_v1/hdfs_v1_reservoir_300000_seed_42.jsonl` |
| Sample size | 130,046,838 bytes |
| Sample SHA-256 before processing | `a70f15f42bc91cc82c2d530421795ec60d6058659c3dd9f82fead823863ac624` |
| Sample SHA-256 after processing | `a70f15f42bc91cc82c2d530421795ec60d6058659c3dd9f82fead823863ac624` |
| Sampling algorithm / seed | Algorithm R / 42 |
| Sample records | 300,000 |
| Selected source-line SHA-256 | `fa79741135d4b25e2c10b0cb139ea4a7e535950b483e1a436559f75056554b1e` |

The source dataset identity copied from the original sampling metadata is
LogHub HDFS v1, `Data/raw/hdfs/HDFS.log`, 1,577,982,906 bytes, SHA-256
`0783096174d7832c618337f9609e06e04abd86ddd7089b3c12b407e63bfebc52`.
These source identity values were inherited from metadata; the original HDFS
file was not opened or rehashed during Phase 4.5.

## Processing and Schema

| Property | Value |
|---|---|
| Records written and read back | 300,000 |
| Schema version | `hdfs_v1_features_v1` |
| Parser version | `hdfs_parser_v1` |
| Normalizer version | `hdfs_normalizer_v1` |
| Feature extractor version | `hdfs_v1_features_v1` |
| Python version | 3.12.10 |
| End-to-end processing duration | 74.390969 seconds |

The output contains the source line and raw line; parsed date/time tokens,
timestamp text, third field, severity, logger, and all block IDs; original,
cleaned, and normalized messages; event/operation/responder fields; numeric
features; and optional endpoint attributes. Existing parser, normalizer, and
extractor behavior is reused. The sample predates serialized `block_ids`, so
they were derived by reparsing its stored `raw_line`.

## Validation Results

| Validation | Result |
|---|---:|
| Sample checksum matched metadata before processing | PASS |
| Sample checksum unchanged after processing | PASS |
| Output record count equals sample count | PASS (300,000) |
| Missing source line numbers | 0 |
| Duplicate source line references | 0 |
| Reordered source references | 0 |
| Selected source-line hash matches metadata | PASS |
| Malformed or blank sample rows | 0 |
| Stored parser-field mismatches | 0 |
| Raw-line mismatches | 0 |
| Original-message mismatches | 0 |
| Block-ID consistency mismatches | 0 |
| Endpoint consistency mismatches | 0 |
| Feature type/schema mismatches | 0 |
| Normalized-message mismatches | 0 |
| Streaming read-back checksum | Matches generated output |
| Repeat-run output checksum | Matches generated output |
| Original HDFS source opened by generator | No |

The output SHA-256 was
`d5e6e7e8bcee85631a9a183b6b2d18ea4e62eec3ea784da6ac46dacdfbe1cb3f`
when generated, read back, and independently regenerated to a temporary
location. Source-line numbers remained strictly increasing and their digest
matched the sampling metadata. All rows were type-checked against the
documented nested feature schema while streaming the output.

### Derived Feature Counts

The processed records contain 337,574 block-ID occurrences and 266,151
recognized IPv4 address tokens. All 300,000 normalized messages differ from
their originals because every sample record has at least one recognized block
ID; this does not remove original message text, identifiers, or raw lines.

| Event category | Records |
|---|---:|
| `block_reception` | 92,819 |
| `block_deletion` | 74,928 |
| `block_storage_update` | 46,325 |
| `packet_response` | 45,484 |
| `data_transfer` | 21,407 |
| `block_allocation` | 15,529 |
| `block_verification` | 3,256 |
| `replication` | 210 |
| `packet_handling` | 40 |
| `block_offset_update` | 2 |

No sample records fell through to `other_unclassified`; unsampled or future
message forms may still remain unclassified.

## Known Limitations

- The dataset represents the deterministic 300,000-record sample, not the
  complete HDFS v1 source.
- JSONL supports streaming and preserves the documented nested schema but is
  larger than a columnar Parquet representation might be.
- Event/operation labels use conservative patterns observed in the sample;
  they are not a complete HDFS event taxonomy.
- Recognized block IDs, IPv4 values, attached ports, and strict job IDs are
  masked in `normalized_message`; the original message and raw line remain
  available alongside parsed fields.
- Timestamp century and timezone, and the third integer field's semantics,
  remain unspecified.
- The source HDFS checksum and size are copied from sampling metadata and
  were not independently checked in this phase because the source file was
  deliberately not read.
- No memory usage measurement is claimed. Processing and read-back are
  implemented as streaming passes.

Phase 4.5 is complete. No vectorization, dimensionality reduction, clustering,
database changes, or Phase 5 work was performed.
