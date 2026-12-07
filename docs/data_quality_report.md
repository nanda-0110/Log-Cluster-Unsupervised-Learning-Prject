# HDFS v1 Sample Data Quality Report

## Scope

Audit of **300,000 records** in the existing deterministic sample. The sample checksum and row count were verified against its metadata before analysis. The original source file was not read.

- Sample SHA-256: `a70f15f42bc91cc82c2d530421795ec60d6058659c3dd9f82fead823863ac624`
- Algorithm/seed: Algorithm R / 42

## Missing and Empty Fields

All parser schema fields are required. An empty message remainder is permitted by the parser; other empty fields are reported as quality issues.

| Field | Missing | Null | Empty string | Whitespace only | Type mismatch |
|---|---:|---:|---:|---:|---:|
| line_number | 0 | 0 | 0 | 0 | 0 |
| date_token | 0 | 0 | 0 | 0 | 0 |
| time_token | 0 | 0 | 0 | 0 | 0 |
| timestamp_text | 0 | 0 | 0 | 0 | 0 |
| integer_field | 0 | 0 | 0 | 0 | 0 |
| severity | 0 | 0 | 0 | 0 | 0 |
| logger | 0 | 0 | 0 | 0 | 0 |
| message | 0 | 0 | 0 | 0 | 0 |
| raw_line | 0 | 0 | 0 | 0 | 0 |

## Duplicates

Exact raw-line duplicate groups: 2; excess repeated records: 2.
Duplicate parsed-content groups (provenance line number and raw-line formatting excluded): 2; excess repeated records: 2.
Duplicates are reported, not removed; repeated events may be legitimate.

## Timestamp Quality

Valid/invalid: 300,000 / 0; ambiguous leap-day tokens: 0.
Adjacent source-order token comparisons: 0 out of order, 224,559 equal, 75,440 increasing.
Repeated timestamp groups: 54,599; excess records in those groups: 224,559.
Token order is not proof of real-world timezone ordering; no century or timezone is inferred.

## Severity and Logger

Distinct severity values: 2; unexpected token-shape values: 0 distinct.
Distinct logger values: 9; outside observed logger shape: 0 distinct.
No closed severity allowlist is assumed; observed values and frequencies are in the summary JSON.

## Block IDs

Records with zero/one/multiple block-like tokens: 0 / 262,426 / 37,574.
Valid-looking block-ID occurrences/distinct IDs: 337,574 / 233,185; malformed-looking tokens: 0 occurrences across 0 distinct tokens.

## Parser Integrity and Provenance

Raw-line round trips succeeded for 300,000 records; 0 stored message fields differed from reparsing raw_line.
Selected source line number hash matches metadata: True.
Raw line fields were reparsed and compared with stored parsed fields. The original source was not opened, so byte-for-byte comparison against source line contents was not performed.

## Template Collision Review

Templates with multiple original messages: 26 of 32; potential over-normalization flagged for 26.
The audit reused the existing template normalization rules without changing them. Flags are review heuristics, not proof that event meanings were merged.

| Template | Variants | Review reason | Representative originals |
|---|---:|---|---|
| `Receiving block <BLOCK_ID> src: <IP>:<PORT> dest: <IP>:<PORT>` | 46615 | Review: normalization masks <BLOCK_ID>, <IP>, <PORT>, which may encode event-relevant values. | `1× Receiving block blk_-1000297946873432694 src: /10.250.5.161:54672 dest: /10.250.5.161:50010; 1× Receiving block blk_-1000528972392289655 src: /10.251.42.16:33591 dest: /10.251.42.16:50010; 1× Receiving block blk_-1000927344760357676 src: /10.251.30.101:50844 dest: /10.251.30.101:50010` |
| `BLOCK* NameSystem.addStoredBlock: blockMap updated: <IP>:<PORT> is added to <BLOCK_ID> size <NUMBER>` | 46260 | Review: normalization masks <BLOCK_ID>, <IP>, <PORT>, <NUMBER>, which may encode event-relevant values. | `2× BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.251.123.33:50010 is added to blk_-5140072410813878235 size 67108864; 2× BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.251.123.33:50010 is added to blk_-5928026131446288727 size 67108864; 2× BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.251.39.160:50010 is added to blk_393484080492133202 size 67108864` |
| `Received block <BLOCK_ID> of size <NUMBER> from <IP>` | 45597 | Review: normalization masks <BLOCK_ID>, <IP>, <NUMBER>, which may encode event-relevant values. | `2× Received block blk_-1049560259079958650 of size 67108864 from /10.250.10.223; 2× Received block blk_-106029835020498811 of size 67108864 from /10.251.195.70; 2× Received block blk_-1239445919276959018 of size 67108864 from /10.251.43.115` |
| `PacketResponder <NUMBER> for block <BLOCK_ID> terminating` | 45481 | Review: normalization masks <BLOCK_ID>, <NUMBER>, which may encode event-relevant values. | `1× PacketResponder 0 for block blk_-100121484143937495 terminating; 1× PacketResponder 0 for block blk_-1004932034520614920 terminating; 1× PacketResponder 0 for block blk_-1006237189464580112 terminating` |
| `Deleting block <BLOCK_ID> file <PATH>` | 37517 | Review: normalization masks <BLOCK_ID>, <PATH>, which may encode event-relevant values. | `3× Deleting block blk_-4683893696674750906 file /mnt/hadoop/dfs/data/current/blk_-4683893696674750906; 2× Deleting block blk_-1094715560250904170 file /mnt/hadoop/dfs/data/current/blk_-1094715560250904170; 2× Deleting block blk_-1513964997436925173 file /mnt/hadoop/dfs/data/current/blk_-1513964997436925173` |
| `BLOCK* NameSystem.delete: <BLOCK_ID> is added to invalidSet of <IP>:<PORT>` | 37199 | Review: normalization masks <BLOCK_ID>, <IP>, <PORT>, which may encode event-relevant values. | `1× BLOCK* NameSystem.delete: blk_-1001278968751834896 is added to invalidSet of 10.251.202.209:50010; 1× BLOCK* NameSystem.delete: blk_-1001816331768897973 is added to invalidSet of 10.250.11.100:50010; 1× BLOCK* NameSystem.delete: blk_-1002071346551801562 is added to invalidSet of 10.250.11.53:50010` |
| `BLOCK* NameSystem.allocateBlock: <PATH> <BLOCK_ID>` | 15529 | Review: normalization masks <BLOCK_ID>, <PATH>, which may encode event-relevant values. | `1× BLOCK* NameSystem.allocateBlock: /mnt/hadoop/mapred/system/job_200811092030_0007/job.xml. blk_-3410519084840469999; 1× BLOCK* NameSystem.allocateBlock: /mnt/hadoop/mapred/system/job_200811092030_0008/job.jar. blk_-6733633410518629177; 1× BLOCK* NameSystem.allocateBlock: /mnt/hadoop/mapred/system/job_200811101024_0004/job.split. blk_4074684427678134079` |
| `<IP>:<PORT> Served block <BLOCK_ID> to <IP>` | 11246 | Review: normalization masks <BLOCK_ID>, <IP>, <PORT>, which may encode event-relevant values. | `3× 10.251.203.166:50010 Served block blk_-4429024033916078099 to /10.251.75.49; 3× 10.251.214.32:50010 Served block blk_-60984323609114697 to /10.251.214.32; 2× 10.250.10.100:50010 Served block blk_-8637013804973448446 to /10.250.10.100` |
| `<IP>:<PORT>:Got exception while serving <BLOCK_ID> to <IP>:` | 9516 | Review: normalization masks <BLOCK_ID>, <IP>, <PORT>, which may encode event-relevant values. | `2× 10.250.10.100:50010:Got exception while serving blk_1237687308864476993 to /10.250.10.100:; 2× 10.250.10.100:50010:Got exception while serving blk_892838882780537400 to /10.251.39.144:; 2× 10.250.10.6:50010:Got exception while serving blk_-5950249832413179417 to /10.250.10.6:` |
| `Verification succeeded for <BLOCK_ID>` | 3225 | Review: normalization masks <BLOCK_ID>, which may encode event-relevant values. | `2× Verification succeeded for blk_-1221909939319889404; 2× Verification succeeded for blk_-1493804050555627445; 2× Verification succeeded for blk_-1882975954539090550` |

## Limitations

- All counts describe the 300,000-record reservoir sample, not the complete source dataset.
- The source was intentionally not reopened; raw-line preservation was checked by reparsing the stored raw_line field and matching the sampled original-line-number hash.
- Timestamp ordering compares source-line-order YYMMDD HHMMSS tokens only. No century or timezone is inferred, and token order is not proof of real-world chronology.
- The block-ID rule is lexical and based on observed examples, not an authoritative HDFS specification.
- Potential template collisions are selected by placeholder class (block/job IDs, IP, port, path, or generic number); representative messages require domain review.

## Outputs

- Structured files: `storage/processed/hdfs_v1/quality/`.
- No record was removed or rewritten.
