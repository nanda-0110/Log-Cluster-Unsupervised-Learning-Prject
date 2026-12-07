# HDFS v1 Normalization Validation Report

## Summary

The conservative normalizer `hdfs_v1_conservative_v1` was applied in a
streaming validation pass to the existing sample only. No normalized dataset
was written.

| Measure | Result |
|---|---:|
| Sample records/messages processed | 300,000 |
| Distinct original message strings | 299,339 |
| Distinct normalized message strings (exact output strings) | 17,399 |
| Messages changed from original | 300,000 (100.000000%) |
| Messages changed by boundary cleaning | 0 (0.000000%) |
| Distinct outputs among the 26 flagged groups | 17,393 |
| Same normalized output shared across two flagged groups | 0 |

These are exact counts of this new normalizer's outputs. They are **not
equivalent to or directly comparable with** the 32 earlier profiling
templates, which used whole-path and generic-number placeholders. The new
normalizer keeps numeric values and path distinctions, so it deliberately
produces more distinct strings.

## Sample Integrity and Reproducibility

- Sample path was resolved through sampling metadata:
  `storage/processed/hdfs_v1/hdfs_v1_reservoir_300000_seed_42.jsonl`.
- SHA-256 was verified against metadata **before** normalization:
  `a70f15f42bc91cc82c2d530421795ec60d6058659c3dd9f82fead823863ac624`.
- The sample was streamed; original messages were not retained as a dataset.
- The sample checksum still matched after the processing and repeat passes.
- Reapplying normalization to the same 300,000 input messages produced the
  same ordered normalized-output SHA-256:
  `e7f699a5356f9af9366800547d1fed53ddc104013b099f78c8e9f1b7a8d7cb64`.
- `NormalizationResult.original_message` matched the input message on every
  record. No sample line, metadata, source file, or previous report was
  modified. The original 1.47 GiB source and anomaly labels were not accessed.

The validation used temporary sorted runs for exact distinct counts and
collision comparisons; no final processed dataset was generated. The complete
validation job took approximately 23.6 seconds in this environment.

## Cleaning and Rule Counts

Counts below are token-occurrence replacements, not distinct values or
per-message counts.

| Rule | Replacement occurrences | Behavior |
|---|---:|---|
| Block IDs | 337,574 | Recognized `blk_-?\d+` values become `<BLOCK_ID>`. |
| IPv4 addresses | 266,151 | Valid dotted-quad endpoint tokens become `<IP>`; an original slash is retained. |
| Endpoint ports | 199,224 | Valid ports attached to recognized IPv4 endpoints become `<PORT>`. |
| Job IDs | 3 | Only the strict numeric `job_<digits>_<digits>` pattern matched. |
| Boundary cleaning | 0 changed messages | No sampled message had leading/trailing spaces, tabs, CR, or LF to trim. |

All 300,000 messages changed because every sampled message contained at least
one recognized block ID. Generic numeric values, including sizes, offsets,
responder values, counts, and timeouts, were not replaced.

## Representative Before/After Examples

### T07: job artifact paths

The recognized job ID changes, while the path and filename extension remain.
These outputs stay distinct:

```text
Before: BLOCK* NameSystem.allocateBlock: /mnt/hadoop/mapred/system/job_200811092030_0007/job.xml. blk_-3410519084840469999
After:  BLOCK* NameSystem.allocateBlock: /mnt/hadoop/mapred/system/<JOB_ID>/job.xml. <BLOCK_ID>
```

```text
Before: BLOCK* NameSystem.allocateBlock: /mnt/hadoop/mapred/system/job_200811092030_0008/job.jar. blk_-6733633410518629177
After:  BLOCK* NameSystem.allocateBlock: /mnt/hadoop/mapred/system/<JOB_ID>/job.jar. <BLOCK_ID>
```

```text
Before: BLOCK* NameSystem.allocateBlock: /mnt/hadoop/mapred/system/job_200811101024_0004/job.split. blk_4074684427678134079
After:  BLOCK* NameSystem.allocateBlock: /mnt/hadoop/mapred/system/<JOB_ID>/job.split. <BLOCK_ID>
```

Most T07 paths have `_task_.../part-...` components. Those are not matched as
job IDs and remain unchanged. Consequently T07 has 11,860 distinct normalized
outputs for 15,529 occurrences. This high cardinality is intentional: task
and part values were not classified as irrelevant.

### T05: directory structure

```text
Before: Deleting block blk_-1608999687919862906 file /mnt/hadoop/dfs/data/current/blk_-1608999687919862906
After:  Deleting block <BLOCK_ID> file /mnt/hadoop/dfs/data/current/<BLOCK_ID>
```

```text
Before: Deleting block blk_-4304326910587241051 file /mnt/hadoop/dfs/data/current/subdir44/blk_-4304326910587241051
After:  Deleting block <BLOCK_ID> file /mnt/hadoop/dfs/data/current/subdir44/<BLOCK_ID>
```

The `current` and `subdir44` paths remain different; T05 produces 65 distinct
normalized outputs.

### Numbers and endpoint roles

```text
Before: BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.250.11.100:50010 is added to blk_-3544583377289625738 size 11971
After:  BLOCK* NameSystem.addStoredBlock: blockMap updated: <IP>:<PORT> is added to <BLOCK_ID> size 11971
```

The endpoint tokens are replaced, but size `11971` remains. T02 contains 2,719
distinct outputs because different sizes are preserved.

```text
Before: Changing block file offset of block blk_2928690555251770634 from 0 to 53280768 meta file offset to 416263
After:  Changing block file offset of block <BLOCK_ID> from 0 to 53280768 meta file offset to 416263
```

Offsets remain literal. Both T25 records therefore remain separate.

## All 26 Flagged Template Outcomes

The source occurrence counts below were rechecked against
`template_collision_report.csv`. “Distinct outputs” counts exact normalized
strings within that prior template group. A single output means different
original messages in that group converge at this normalizer's template level;
it does not establish that the masked entity values are irrelevant.

| ID | Original occurrences | Distinct normalized outputs | Collision review |
|---|---:|---:|---|
| T01 | 46,615 | 1 | Same receive structure; block IDs and both endpoint values are masked. Entity/network correlation requires the original. |
| T02 | 46,263 | 2,719 | Size values remain and split outputs; block and node identities are masked. |
| T03 | 46,030 | 2,687 | Size values remain; block and source IP are masked. |
| T04 | 45,481 | 3 | Responder values 0, 1, and 2 remain; block IDs are masked. |
| T05 | 37,574 | 65 | Block IDs are masked, while `current`/`subdirN` and other path distinctions remain. |
| T06 | 37,199 | 1 | `invalidSet` operation remains; block and node endpoint values are masked. |
| T07 | 15,529 | 11,860 | Artifact suffixes remain; three recognized job IDs are masked. `_task_...` and `part-...` values remain, yielding high cardinality. |
| T08 | 11,352 | 1 | `Served block` structure remains; block and host identities are masked. |
| T09 | 9,545 | 1 | Serving-exception wording remains; block and endpoint identities are masked. |
| T10 | 3,256 | 1 | Verification-success wording remains; block IDs are masked. |
| T11 | 206 | 1 | Replication operation and endpoint positions remain; block/node identities are masked. |
| T12 | 200 | 1 | Transmission wording remains; block and endpoint identities are masked. |
| T13 | 194 | 1 | Transfer-thread wording remains; block and endpoint identities are masked. |
| T14 | 174 | 30 | Size values remain; block IDs, IPs, and attached ports are masked. |
| T15 | 155 | 1 | Error/status wording remains; block IDs are masked. |
| T16 | 96 | 1 | `writeBlock` and IOException wording remain; block IDs are masked. |
| T17 | 40 | 1 | Empty-packet event wording remains; block IDs are masked. Repeated records are retained. |
| T18 | 33 | 5 | `Redundant` and WARN context remain; size values remain, block/node identities are masked. |
| T19 | 29 | 4 | `does not belong to any file` remains distinct; size values remain, block/node identities are masked. |
| T20 | 4 | 1 | Additional recipient shape remains distinct from T13; block and endpoint values are masked. |
| T21 | 4 | 1 | `receiveBlock` and connection-reset exception remain; block IDs are masked. |
| T22 | 4 | 1 | EOF exception wording remains distinct from T21/T23; block IDs are masked. |
| T23 | 4 | 1 | `writeBlock` and connection-reset wording remain distinct from T22; block IDs are masked. |
| T24 | 3 | 1 | Timeout event wording remains; block IDs are masked. |
| T25 | 2 | 2 | Block IDs are masked; offset values remain, so the two examples stay distinct. |
| T26 | 2 | 2 | Block IDs and endpoint values are masked; responder numbers and timeout values remain, so both outputs stay distinct. |

No identical normalized string was shared by two different flagged template
IDs. Literal operation, status, and exception text preserved the distinctions
between T18/T19 and T21/T22/T23. However, the one-output groups still merge
messages that differ in block or endpoint identity; use the original message
and parser fields when those distinctions matter. T07 also retains many
task/part-specific strings rather than aggressively collapsing them.

## Remaining Risks and Limitations

- The normalizer deliberately hides block, host, port, and recognized job
  identity in its derived string. Event lifecycle or topology analysis must
  use the original message and parsed record fields.
- The IPv4 rule is lexical. A valid dotted quad in an unrelated future message
  would also be recognized; the current sample does not prove that every such
  token is a network endpoint.
- Only three sample tokens matched the strict job-ID rule. Other job-ID
  formats remain unnormalized.
- T07's retained task IDs and part numbers make many normalized strings
  distinct. Whether those should become structured fields is unresolved and
  should not be decided by broad numeric replacement.
- This audit covers the sample, not the full HDFS source. Rare or unseen
  message forms may behave differently.
- Original messages remain the evidence source; normalized strings alone are
  not sufficient to conclude that all event meanings are preserved.
