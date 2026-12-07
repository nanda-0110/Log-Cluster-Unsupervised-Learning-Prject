# HDFS v1 Feature Extraction Validation Report

## Scope and Method

The existing 300,000-record reservoir sample was processed in streaming mode.
Each stored `raw_line` was reparsed, then passed to the versioned feature
extractor. Exact original and normalized message counts were computed with
bounded-memory spill counters. The original HDFS source was not opened, no
anomaly labels were used, and no feature dataset was written.

- Sample: `storage/processed/hdfs_v1/hdfs_v1_reservoir_300000_seed_42.jsonl`
- Sampling: Algorithm R, seed 42
- Sample SHA-256 before processing:
  `a70f15f42bc91cc82c2d530421795ec60d6058659c3dd9f82fead823863ac624`
- Sample SHA-256 after processing:
  `a70f15f42bc91cc82c2d530421795ec60d6058659c3dd9f82fead823863ac624`

## Integrity and Traceability

| Check | Result |
|---|---:|
| Records processed | 300,000 |
| Blank JSONL records | 0 |
| Malformed raw lines | 0 |
| Stored parser-field mismatches | 0 |
| Original-message mismatches | 0 |
| Out-of-order source line numbers | 0 |
| Selected source-line SHA-256 | `fa79741135d4b25e2c10b0cb139ea4a7e535950b483e1a436559f75056554b1e` |
| Selected source-line hash matches metadata | Yes |
| Sample checksum unchanged | Yes |

The sample JSONL predates the parser's `block_ids` field. Block IDs were
therefore derived by reparsing each stored `raw_line`; the sample was not
modified. The parsed date/time tokens, third field, severity, logger, message,
raw line, and line number all matched their stored JSON values.

## Message and Normalization Counts

| Measure | Count |
|---|---:|
| Original message records | 300,000 |
| Distinct exact original messages | 299,339 |
| Distinct exact normalized messages | 17,399 |
| Messages changed by normalization | 300,000 (100.000%) |
| Messages changed by cleaning alone | 0 |
| Block-ID occurrences replaced | 337,574 |
| IPv4 address occurrences recognized | 266,151 |
| Attached valid port occurrences recognized | 199,224 |
| Strict job-ID occurrences replaced | 3 |

All records contain at least one block ID, accounting for the 100% normalized
message change rate. This count is the number of distinct exact strings from
the current normalizer. It is not equivalent to the **32 broad templates**
reported by the earlier profiling process, which used different normalization
rules.

## Feature Distributions

### Event Categories

Categories are selected by explicit observed message patterns. Percentages use
all 300,000 sample records.

| Category | Records | Percent |
|---|---:|---:|
| `block_reception` | 92,819 | 30.939667% |
| `block_deletion` | 74,928 | 24.976000% |
| `block_storage_update` | 46,325 | 15.441667% |
| `packet_response` | 45,484 | 15.161333% |
| `data_transfer` | 21,407 | 7.135667% |
| `block_allocation` | 15,529 | 5.176333% |
| `block_verification` | 3,256 | 1.085333% |
| `replication` | 210 | 0.070000% |
| `packet_handling` | 40 | 0.013333% |
| `block_offset_update` | 2 | 0.000667% |
| `other_unclassified` | 0 | 0.000000% |

Every sample message matched one of these explicit patterns. This is sample
coverage, not a guarantee that future or unsampled messages will be
classified.

### Severity and Loggers

| Severity | Records |
|---|---:|
| INFO | 290,263 |
| WARN | 9,737 |

The sample contains nine distinct loggers:

| Logger | Records |
|---|---:|
| `dfs.FSNamesystem` | 99,260 |
| `dfs.DataNode$PacketResponder` | 91,514 |
| `dfs.DataNode$DataXceiver` | 67,791 |
| `dfs.FSDataset` | 37,729 |
| `dfs.DataBlockScanner` | 3,256 |
| `dfs.DataNode$DataTransfer` | 201 |
| `dfs.DataNode` | 198 |
| `dfs.DataNode$BlockReceiver` | 48 |
| `dfs.PendingReplicationBlocks$PendingReplicationMonitor` | 3 |

### Block IDs and IPv4 Tokens

| Occurrences per record | Records |
|---:|---:|
| 1 block ID | 262,426 |
| 2 block IDs | 37,574 |

| Recognized IPv4 address tokens per record | Records |
|---:|---:|
| 0 | 102,150 |
| 1 | 129,554 |
| 2 | 68,291 |
| 3 | 5 |

Recognized endpoint context labels were: unlabeled 104,970; `src` 46,789;
`dest` 46,789; `from` 46,030; `to` 21,296; `datanode(s)` 207; `on` 62;
`local` 4; and `remote` 4. Unlabeled means an IPv4 token was found without an
immediately preceding recognized label; it does not mean the address was
dropped.

### Contextual Numeric Attributes

| Attribute | Occurrences |
|---|---:|
| `size_value` | 92,529 |
| `block_file_offset_old` | 2 |
| `block_file_offset_new` | 2 |
| `meta_file_offset` | 2 |
| `timeout_remaining` | 4 |

`size_value` remains context-bound to `size <digits>`; no unit is inferred.
The offset fields are captured only from the observed full offset-change
structure. The timeout field is captured only when followed by
`millis timeout left`. Other numbers, including third fields, IDs, ports, and
responder tokens, are not treated as measurements.

## Representative Actual Messages

| Category | Original message | Normalized message |
|---|---|---|
| `block_reception` | `Receiving block blk_-6535155942125829332 src: /10.251.125.193:39202 dest: /10.251.125.193:50010` | `Receiving block <BLOCK_ID> src: /<IP>:<PORT> dest: /<IP>:<PORT>` |
| `block_storage_update` | `BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.250.11.100:50010 is added to blk_-3544583377289625738 size 11971` | `BLOCK* NameSystem.addStoredBlock: blockMap updated: <IP>:<PORT> is added to <BLOCK_ID> size 11971` |
| `block_offset_update` | `Changing block file offset of block blk_4241467193520768333 from 0 to 30867456 meta file offset to 241159` | `Changing block file offset of block <BLOCK_ID> from 0 to 30867456 meta file offset to 241159` |
| `block_allocation` | `BLOCK* NameSystem.allocateBlock: /user/root/rand/_temporary/_task_200811092030_0001_m_000005_0/part-00005. blk_3947106522258141922` | `BLOCK* NameSystem.allocateBlock: /user/root/rand/_temporary/_task_200811092030_0001_m_000005_0/part-00005. <BLOCK_ID>` |
| `packet_response` | `PacketResponder 1 for block blk_3098154771341398925 terminating` | `PacketResponder 1 for block <BLOCK_ID> terminating` |
| `data_transfer` | `10.250.14.224:50010 Served block blk_-1608999687919862906 to /10.251.31.5` | `<IP>:<PORT> Served block <BLOCK_ID> to /<IP>` |
| `block_deletion` | `Deleting block blk_-4304326910587241051 file /mnt/hadoop/dfs/data/current/subdir44/blk_-4304326910587241051` | `Deleting block <BLOCK_ID> file /mnt/hadoop/dfs/data/current/subdir44/<BLOCK_ID>` |
| `replication` | `BLOCK* ask 10.251.199.225:50010 to replicate blk_3584224065406961324 to datanode(s) 10.251.203.179:50010` | `BLOCK* ask <IP>:<PORT> to replicate <BLOCK_ID> to datanode(s) <IP>:<PORT>` |

## Limitations and Unresolved Cases

- These counts and categories describe only the deterministic sample, not the
  full HDFS v1 corpus.
- The observed patterns supported a category for every sample record, but
  unmatched future messages remain possible and should remain unclassified
  rather than being forced into a category.
- Endpoint context labels are local lexical hints, not verified network roles.
- Numeric extraction is intentionally narrow. Other number-bearing message
  patterns remain in text until separately reviewed and justified.
- No timestamp century or timezone was inferred.
- `normalized_message` is a feature view, not a replacement for the preserved
  original message, raw line, source line number, or parsed identifiers.
