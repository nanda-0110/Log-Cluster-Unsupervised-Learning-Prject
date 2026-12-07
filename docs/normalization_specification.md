# HDFS v1 Message Cleaning and Normalization Specification

## Scope and Data Contract

This specification defines a separate, conservative message normalizer for
LogHub HDFS v1. Parsing remains in `hdfs.py`; normalization accepts either a
message string or `ParsedHdfsRecord` and does not change the record, sample, or
source message.
The implementation version recorded in processed-dataset metadata is
`hdfs_normalizer_v1`.

Each result contains:

| Representation | Meaning |
|---|---|
| `original_message` | Exact message value supplied by the caller. |
| `cleaned_message` | Original message with only surrounding spaces, tabs, CR, and LF removed. Internal whitespace and punctuation are unchanged. |
| `normalized_message` | A separate view derived from the cleaned value using only the rules below. |

`NormalizationRuleCounts` reports occurrences replaced for block IDs, IPv4
addresses, endpoint ports, and job IDs. Severity, logger, timestamp, source
line number, `raw_line`, and parsed `block_ids` remain fields on the original
record; they are not discarded or overwritten by this module.

## Cleaning Rules

- Remove only leading/trailing ASCII spaces, tabs, CR, and LF from the message
  view. Parser-produced messages normally have no line terminator; this also
  makes direct message inputs consistent.
- Do not collapse repeated internal spaces, remove punctuation, rewrite
  operation names, or trim content from the original message.
- A whitespace-only message cleans to an empty string. An empty input remains
  empty.
- Cleaning changes are counted separately from token normalization.

## Normalization Rules

Rules run in this order: context-bounded IPv4 endpoints, recognized job IDs,
then block IDs. No broad path or generic-number rule is applied.

| Token | Recognition and replacement | Intentionally preserved |
|---|---|---|
| IPv4 address | A complete dotted-quad token with each octet in 0-255 and token boundaries becomes `<IP>`. If it had a leading slash, the slash remains (for example `/<IP>`). | Surrounding labels and punctuation such as `src`, `dest`, `local`, `remote`, `from`, and `to`. |
| Endpoint port | A one-to-five digit port attached directly to a recognized IPv4 address is replaced with `:<PORT>` only when its value is 0-65535. | Bare numbers, `port 50010`, size values, offsets, responder values, counts, and invalid/out-of-range endpoint suffixes. |
| HDFS job ID | A case-insensitive `job_` followed by at least six digits, an underscore, and one or more digits becomes `<JOB_ID>`. | Parent directories, separators, suffix filenames, extensions, and task/partition identifiers that do not match this job-ID structure. |
| HDFS block ID | A case-insensitive token matching `blk_-?\d+` becomes `<BLOCK_ID>`. Every occurrence is replaced, including repeated IDs and IDs embedded in paths. | The rest of the path/message, including directory names and filename extensions. |

The IP matcher is token-specific rather than a generic numeric matcher. A port
is eligible only when attached to a recognized IPv4 token; the normalizer does
not replace every `:number` or every number. The current matcher is lexical
and does not infer network roles: role words and their positions remain
visible, but host/port values are masked in `normalized_message`.

## Rules Intentionally Not Applied

- No generic `<PATH>` replacement. Directory structure and complete paths
  remain, except for independently recognized job/block ID tokens.
- No blanket `<NUMBER>` replacement. Sizes, offsets, responder numbers,
  timeouts, counts, and operation-specific parameters remain literal.
- No generic IP-like or version-number replacement: an IPv4-shaped value must
  have valid octets and token boundaries.
- No rewriting of severity words, logger/component names, operation names,
  event verbs, status text, exception classes, punctuation, or message order.
- No deduplication, token sorting, lowercasing of original text, or
  normalization of internal whitespace.

## Collision Protection Decisions

The decisions below use the 26 sample collisions documented in
[`template_collision_analysis.md`](./template_collision_analysis.md). The
normalizer keeps raw/original messages alongside normalized views; a
normalized string is not a substitute for source provenance or entity fields.

- **T07 allocation paths:** normalize only the three job IDs that match the
  strict pattern. Preserve `job.xml`, `job.jar`, and `job.split` and all path
  structure. The sample also has `_task_.../part-...` paths; task IDs and part
  numbers do not match the job-ID rule and remain unchanged.
- **T05 delete paths:** replace block IDs inside paths but keep `current`,
  `subdirN`, and all other path components. The two observed location forms
  therefore remain distinguishable.
- **T02, T03, T14, T18, and T19:** block IDs/endpoints may be masked, but size
  values remain literal. `Redundant`, `blockMap updated`, and
  `does not belong to any file` remain distinct operation/status text.
- **T04 and T26:** responder values and timeout values remain literal.
  Endpoint IPs/ports in T26 may be masked; responder/timeout distinctions
  remain.
- **T25:** all offset values remain literal.
- **T21, T22, and T23:** operation and exception text is not rewritten, so
  connection-reset and EOF exception families remain distinct.
- **T01, T06, T08-T13, T15-T17, and T20-T24:** block IDs and/or endpoint
  values may converge to one event-shaped normalized string per flagged
  group. This is intentional template-level grouping only; it loses entity
  identity in the normalized view. Keep the original message and parser
  fields for tracing, host analysis, and event joins.
- No identical normalized output was observed across different flagged
  groups in the sample. This does not prove that the rules cannot collide on
  unseen HDFS v1 records.

The exact output counts and remaining per-group risks from applying these
rules to the sample are recorded in
[`normalization_validation_report.md`](./normalization_validation_report.md).
Those counts are exact normalized-message counts and are not directly
comparable to the earlier 32 templates generated by whole-path and generic
number replacement.

## Examples

### Recognized block, endpoint, and job IDs

```text
Before: Receiving block blk_-1 src: /10.250.1.2:54106 /mnt/hadoop/job_200811092030_0007/job.xml size 67108864
After:  Receiving block <BLOCK_ID> src: /<IP>:<PORT> /mnt/hadoop/<JOB_ID>/job.xml size 67108864
```

### T07 artifact paths stay distinct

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

### Distinct HDFS data paths stay distinct

```text
Before: Deleting block blk_-1608999687919862906 file /mnt/hadoop/dfs/data/current/blk_-1608999687919862906
After:  Deleting block <BLOCK_ID> file /mnt/hadoop/dfs/data/current/<BLOCK_ID>
```

```text
Before: Deleting block blk_-4304326910587241051 file /mnt/hadoop/dfs/data/current/subdir44/blk_-4304326910587241051
After:  Deleting block <BLOCK_ID> file /mnt/hadoop/dfs/data/current/subdir44/<BLOCK_ID>
```

### Numeric event values stay literal

```text
Before: Changing block file offset of block blk_2928690555251770634 from 0 to 53280768 meta file offset to 416263
After:  Changing block file offset of block <BLOCK_ID> from 0 to 53280768 meta file offset to 416263
```

`job.xml`, `job.jar`, `job.split`, offset values, and task/part path components
are examples of distinctions intentionally preserved. `original_message`
remains available even when a block ID, endpoint address, endpoint port, or
recognized job ID is replaced in `normalized_message`.

## Known Limitations

- This is a conservative HDFS v1 lexical normalizer, not a complete HDFS
  message grammar or semantic parser.
- A valid dotted-quad token is treated as an IP address even if a future
  message uses that syntax for a non-network value. Conversely, unsupported
  address formats are left unchanged.
- Ports are normalized only when attached to a recognized IPv4 token. Other
  endpoint encodings remain unnormalized.
- The job-ID pattern intentionally recognizes only the observed numeric
  `job_<digits>_<digits>` form; other job-ID formats are preserved.
- Masking block IDs, IPs, ports, and recognized job IDs can still erase
  information from the normalized view. Keep the original message and
  structured parser fields for all downstream use.
- HDFS v1 sample results do not establish that these rules cover every
  full-dataset message or every possible future log form.
