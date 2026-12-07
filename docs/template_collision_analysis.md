# HDFS v1 Message-Template Collision Analysis

## Executive Summary

This investigation examines all 26 templates flagged by the existing quality
audit, using only the verified 300,000-record JSONL sample. The sample SHA-256
matched metadata before and after the streaming inspection:

`a70f15f42bc91cc82c2d530421795ec60d6058659c3dd9f82fead823863ac624`

The sample contains 26 flagged normalized templates, representing the
occurrence counts listed below. A stream over the sample reproduced every
template occurrence count and the selected-line-number hash. Each flagged
template had one observed logger and one observed severity in this sample.

The investigation found **no demonstrated merge of different literal
operation verbs, exception classes, or severity levels within a flagged
template**: those words remain in the normalized template. However, the rules
discard values that can carry useful event context. The clearest risk is
`T07`: paths for `job.xml`, `job.jar`, and `job.split` become the same
`<PATH>` placeholder. `T05` also hides storage subdirectory differences.
Numeric normalization discards varying sizes, offsets, responder numbers, and
timeouts. These are potentially meaningful distinctions even where the broad
operation remains the same. Their exact domain semantics are not established
by this sample alone.

**Recommendation:** do not use the current normalized templates as the sole
event representation. Keep the existing normalizer unchanged for this phase;
before later preprocessing, preserve raw text and structured values, extract
job IDs before path handling, and replace only context-validated fields in a
separate derived representation.

## Scope and Method

- The sample path came from the sampling metadata's `output_paths.sample`.
- Its SHA-256 was checked against metadata before records were read.
- The JSONL was then streamed one record at a time; it was not loaded into
  memory. The post-scan checksum, 300,000-record count, and selected-line
  number hash matched metadata.
- For each record, the existing `normalize_message_template(message)` was
  applied without changes. Template counts were compared to
  `template_collision_report.csv`.
- Representative messages below are original message strings from the sample
  and preserve their punctuation and values. The collision CSV contains up to
  three frequent representatives per template; selected examples here also
  include observed size, offset, path, and responder-number variations.
- No original HDFS source file, anomaly labels, or other dataset was read.

Template IDs `T01`-`T26` are assigned by descending occurrence count, with
normalized template text as the tie-breaker. Counts are sample counts, not
full-dataset counts.

## Flagged Template Register

| ID | Occurrences / distinct original messages | Normalized template | Replaced tokens | Logger / severity observed |
|---|---:|---|---|---|
| T01 | 46,615 / 46,615 | `Receiving block <BLOCK_ID> src: <IP>:<PORT> dest: <IP>:<PORT>` | block ID, IP, port | `dfs.DataNode$DataXceiver` / INFO |
| T02 | 46,263 / 46,260 | `BLOCK* NameSystem.addStoredBlock: blockMap updated: <IP>:<PORT> is added to <BLOCK_ID> size <NUMBER>` | IP, port, block ID, number | `dfs.FSNamesystem` / INFO |
| T03 | 46,030 / 45,597 | `Received block <BLOCK_ID> of size <NUMBER> from <IP>` | block ID, number, IP | `dfs.DataNode$PacketResponder` / INFO |
| T04 | 45,481 / 45,481 | `PacketResponder <NUMBER> for block <BLOCK_ID> terminating` | number, block ID | `dfs.DataNode$PacketResponder` / INFO |
| T05 | 37,574 / 37,517 | `Deleting block <BLOCK_ID> file <PATH>` | block ID, path | `dfs.FSDataset` / INFO |
| T06 | 37,199 / 37,199 | `BLOCK* NameSystem.delete: <BLOCK_ID> is added to invalidSet of <IP>:<PORT>` | block ID, IP, port | `dfs.FSNamesystem` / INFO |
| T07 | 15,529 / 15,529 | `BLOCK* NameSystem.allocateBlock: <PATH> <BLOCK_ID>` | path, block ID | `dfs.FSNamesystem` / INFO |
| T08 | 11,352 / 11,246 | `<IP>:<PORT> Served block <BLOCK_ID> to <IP>` | IP, port, block ID | `dfs.DataNode$DataXceiver` / INFO |
| T09 | 9,545 / 9,516 | `<IP>:<PORT>:Got exception while serving <BLOCK_ID> to <IP>:` | IP, port, block ID | `dfs.DataNode$DataXceiver` / WARN |
| T10 | 3,256 / 3,225 | `Verification succeeded for <BLOCK_ID>` | block ID | `dfs.DataBlockScanner` / INFO |
| T11 | 206 / 206 | `BLOCK* ask <IP>:<PORT> to replicate <BLOCK_ID> to datanode(s) <IP>:<PORT>` | IP, port, block ID | `dfs.FSNamesystem` / INFO |
| T12 | 200 / 200 | `<IP>:<PORT>:Transmitted block <BLOCK_ID> to <IP>:<PORT>` | IP, port, block ID | `dfs.DataNode$DataTransfer` / INFO |
| T13 | 194 / 194 | `<IP>:<PORT> Starting thread to transfer block <BLOCK_ID> to <IP>:<PORT>` | IP, port, block ID | `dfs.DataNode` / INFO |
| T14 | 174 / 174 | `Received block <BLOCK_ID> src: <IP>:<PORT> dest: <IP>:<PORT> of size <NUMBER>` | block ID, IP, port, number | `dfs.DataNode$DataXceiver` / INFO |
| T15 | 155 / 154 | `Unexpected error trying to delete block <BLOCK_ID>. BlockInfo not found in volumeMap.` | block ID | `dfs.FSDataset` / WARN |
| T16 | 96 / 96 | `writeBlock <BLOCK_ID> received exception java.io.IOException: Could not read from stream` | block ID | `dfs.DataNode$DataXceiver` / INFO |
| T17 | 40 / 39 | `Receiving empty packet for block <BLOCK_ID>` | block ID | `dfs.DataNode$BlockReceiver` / INFO |
| T18 | 33 / 33 | `BLOCK* NameSystem.addStoredBlock: Redundant addStoredBlock request received for <BLOCK_ID> on <IP>:<PORT> size <NUMBER>` | block ID, IP, port, number | `dfs.FSNamesystem` / WARN |
| T19 | 29 / 29 | `BLOCK* NameSystem.addStoredBlock: addStoredBlock request received for <BLOCK_ID> on <IP>:<PORT> size <NUMBER> But it does not belong to any file.` | block ID, IP, port, number | `dfs.FSNamesystem` / INFO |
| T20 | 4 / 4 | `<IP>:<PORT> Starting thread to transfer block <BLOCK_ID> to <IP>:<PORT>, <IP>:<PORT>` | IP, port, block ID | `dfs.DataNode` / INFO |
| T21 | 4 / 4 | `Exception in receiveBlock for block <BLOCK_ID> java.io.IOException: Connection reset by peer` | block ID | `dfs.DataNode$BlockReceiver` / INFO |
| T22 | 4 / 4 | `writeBlock <BLOCK_ID> received exception java.io.EOFException` | block ID | `dfs.DataNode$DataXceiver` / INFO |
| T23 | 4 / 4 | `writeBlock <BLOCK_ID> received exception java.io.IOException: Connection reset by peer` | block ID | `dfs.DataNode$DataXceiver` / INFO |
| T24 | 3 / 3 | `PendingReplicationMonitor timed out block <BLOCK_ID>` | block ID | `dfs.PendingReplicationBlocks$PendingReplicationMonitor` / WARN |
| T25 | 2 / 2 | `Changing block file offset of block <BLOCK_ID> from <NUMBER> to <NUMBER> meta file offset to <NUMBER>` | block ID, number | `dfs.DataNode$BlockReceiver` / INFO |
| T26 | 2 / 2 | `PacketResponder <BLOCK_ID> <NUMBER> Exception java.io.InterruptedIOException: Interruped while waiting for IO on channel java.nio.channels.SocketChannel[connected local=<IP>:<PORT> remote=<IP>:<PORT>]. <NUMBER> millis timeout left.` | block ID, number, IP, port | `dfs.DataNode$PacketResponder` / INFO |

## Per-Template Evidence and Assessment

### T01 - Receiving a block

```text
Receiving block blk_-1000297946873432694 src: /10.250.5.161:54672 dest: /10.250.5.161:50010
Receiving block blk_-1000528972392289655 src: /10.251.42.16:33591 dest: /10.251.42.16:50010
```

Block identity, source/destination IPs, and ports differ; the receive operation
and endpoint roles remain literal. In these examples the destination port is
50010 while source ports differ. No different operation meaning is observed,
but block and network identities are lost by the template.

### T02 - Block-map update

```text
BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.251.123.33:50010 is added to blk_-5140072410813878235 size 67108864
BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.250.11.100:50010 is added to blk_-3544583377289625738 size 11971
```

The block and node vary, and sample sizes include 67,108,864 and 11,971.
The literal `blockMap updated` operation remains stable; size is an operational
attribute, not just a unique identifier.

### T03 - Received block with size and source

```text
Received block blk_-3842070622043972712 of size 3538523 from /10.251.38.197
Received block blk_2206815395636326611 of size 3539240 from /10.251.125.193
```

Block, size, and source IP vary. The same receipt operation is visible, but
size and source may matter for diagnosing transfer behavior.

### T04 - Packet responder termination

```text
PacketResponder 0 for block blk_-100121484143937495 terminating
PacketResponder 1 for block blk_3098154771341398925 terminating
```

The numeric value is observed as 0-2 in this template. It may identify a
responder or sequence, but its semantics are unverified. Replacing it removes
that distinction along with block identity.

### T05 - Delete a block file

```text
Deleting block blk_-4683893696674750906 file /mnt/hadoop/dfs/data/current/blk_-4683893696674750906
Deleting block blk_-4304326910587241051 file /mnt/hadoop/dfs/data/current/subdir44/blk_-4304326910587241051
```

The path rule hides both block IDs embedded in paths and the `current` versus
`subdir44` location. These may encode storage-layout or volume context. The
delete verb is preserved, but blanket path replacement is potentially
over-normalizing.

### T06 - Add a block to invalidSet

```text
BLOCK* NameSystem.delete: blk_-1001278968751834896 is added to invalidSet of 10.251.202.209:50010
BLOCK* NameSystem.delete: blk_-1001816331768897973 is added to invalidSet of 10.250.11.100:50010
```

Block and node values vary; port 50010 and the `invalidSet` operation remain
visible. No differing operation or status was observed. Preserve block and
node values separately for correlation.

### T07 - Allocate a block for a path

```text
BLOCK* NameSystem.allocateBlock: /mnt/hadoop/mapred/system/job_200811092030_0007/job.xml. blk_-3410519084840469999
BLOCK* NameSystem.allocateBlock: /mnt/hadoop/mapred/system/job_200811092030_0008/job.jar. blk_-6733633410518629177
BLOCK* NameSystem.allocateBlock: /mnt/hadoop/mapred/system/job_200811101024_0004/job.split. blk_4074684427678134079
```

All paths become `<PATH>`, collapsing different job IDs and targets such as
`job.xml`, `job.jar`, and `job.split`. This is the clearest potential semantic
distinction in the sample: the allocation verb remains the same, but the
resource/workload context differs and should not be discarded without domain
review. The path rule runs before the job-ID rule, so those IDs are absorbed
into `<PATH>` here.

### T08 - Serve a block

```text
10.251.203.166:50010 Served block blk_-4429024033916078099 to /10.251.75.49
10.251.214.32:50010 Served block blk_-60984323609114697 to /10.251.214.32
```

The message retains the serving and recipient positions but masks both host
values, the service port, and block ID. The verb remains stable; host/block
identity may be useful for topology and lifecycle analysis.

### T09 - Exception while serving a block

```text
10.250.10.100:50010:Got exception while serving blk_1237687308864476993 to /10.250.10.100:
10.250.10.100:50010:Got exception while serving blk_892838882780537400 to /10.251.39.144:
```

All observed records are WARN from `dfs.DataNode$DataXceiver`; the exception
wording is stable while block and endpoint values vary. No different exception
class was merged here. The failure endpoint context is nevertheless removed.

### T10 - Successful verification

```text
Verification succeeded for blk_-1221909939319889404
Verification succeeded for blk_-1493804050555627445
```

Only block identity changes in these examples; the success status is preserved.
The placeholder can group this event type only if the block ID is retained
separately for joining verification to other events.

### T11 - Replication request

```text
BLOCK* ask 10.250.10.144:50010 to replicate blk_-1551128657600847064 to datanode(s) 10.250.6.191:50010
BLOCK* ask 10.250.10.144:50010 to replicate blk_-8046691697973304270 to datanode(s) 10.251.127.243:50010
```

The replication operation and endpoint roles remain in the text, while block
and node identities are masked. No distinct operation was observed.

### T12 - Transmit a block

```text
10.250.10.213:50010:Transmitted block blk_-2989729428216397969 to /10.251.126.22:50010
10.250.10.6:50010:Transmitted block blk_-568625255742421553 to /10.251.122.79:50010
```

The transmission verb and source/destination positions remain fixed; endpoints
and block identity vary. Preserve them as structured values if network or
block-lifecycle analysis is needed.

### T13 - Start a transfer thread

```text
10.250.10.100:50010 Starting thread to transfer block blk_-8085441331676575331 to 10.251.123.20:50010
10.250.10.144:50010 Starting thread to transfer block blk_2374266159960919393 to 10.251.25.237:50010
```

All observed records are INFO from `dfs.DataNode`; endpoint roles and the
thread-start operation remain literal. Host and block identities are removed.

### T14 - Receive a block with source and destination

```text
Received block blk_-7305833418743191853 src: /10.250.10.223:46768 dest: /10.250.10.223:50010 of size 3531209
Received block blk_5024705187938108448 src: /10.250.7.32:58378 dest: /10.250.7.32:50010 of size 3557917
```

Source ephemeral ports, destination service port, block IDs, and sizes vary.
The source/destination field positions survive, but the values and size do
not. No different receipt verb is observed.

### T15 - Error deleting a block

```text
Unexpected error trying to delete block blk_7422270761058996355. BlockInfo not found in volumeMap.
Unexpected error trying to delete block blk_-1057046883246694628. BlockInfo not found in volumeMap.
```

The WARN status and error text remain intact; only the block identity is
replaced. The sample does not demonstrate a different error meaning within
this group.

### T16 - `writeBlock` could not read stream

```text
writeBlock blk_-1037382092281707383 received exception java.io.IOException: Could not read from stream
writeBlock blk_-1108184482987490622 received exception java.io.IOException: Could not read from stream
```

The operation and IOException detail remain fixed; block identity changes.
Keep the ID separately for tracing the failed block.

### T17 - Receive an empty packet

```text
Receiving empty packet for block blk_-2947878294416855818
Receiving empty packet for block blk_-1018884555287540953
```

The block value changes. One exact message occurs twice among 40 records;
these repetitions are retained, not deduplicated. No other event distinction
is visible in the examples.

### T18 - Redundant addStoredBlock request

```text
BLOCK* NameSystem.addStoredBlock: Redundant addStoredBlock request received for blk_-1017453146862072685 on 10.251.126.22:50010 size 67108864
BLOCK* NameSystem.addStoredBlock: Redundant addStoredBlock request received for blk_6986079198374183360 on 10.251.39.242:50010 size 28494306
```

All observed records are WARN and retain the `Redundant` status. Size varies
(including 67,108,864 and 28,494,306), so the generic number rule removes a
potentially meaningful operational parameter.

### T19 - Block does not belong to a file

```text
BLOCK* NameSystem.addStoredBlock: addStoredBlock request received for blk_-1498468583874023563 on 10.251.106.10:50010 size 67108864 But it does not belong to any file.
BLOCK* NameSystem.addStoredBlock: addStoredBlock request received for blk_-1772502581387873802 on 10.251.30.101:50010 size 14944693 But it does not belong to any file.
```

The negative status text remains distinct from T18's `Redundant` request and
T02's `blockMap updated` message. The normalizer preserves that distinction,
but discards size and entity/node values.

### T20 - Start transfer thread with an additional endpoint

```text
10.250.10.144:50010 Starting thread to transfer block blk_-5565789237864300427 to 10.250.14.224:50010, 10.251.75.228:50010
10.250.11.85:50010 Starting thread to transfer block blk_-5820341108159367267 to 10.251.42.207:50010, 10.250.17.177:50010
```

The extra comma-separated endpoint remains in the template, so this shape is
not merged with T13. The values of the nodes and block are masked.

### T21 - `receiveBlock` connection reset

```text
Exception in receiveBlock for block blk_-4250706752040073149 java.io.IOException: Connection reset by peer
Exception in receiveBlock for block blk_-4380884313697280861 java.io.IOException: Connection reset by peer
```

The receive operation and connection-reset exception remain literal. Only
block identity changes; no other exception class was observed in this
template.

### T22 - `writeBlock` EOF exception

```text
writeBlock blk_-370867073208864215 received exception java.io.EOFException
writeBlock blk_-5051155910414339630 received exception java.io.EOFException
```

The EOF exception is preserved and remains distinct from T23's connection
reset. Block identity is the only normalized value.

### T23 - `writeBlock` connection reset

```text
writeBlock blk_-539148231797001003 received exception java.io.IOException: Connection reset by peer
writeBlock blk_-6129683979428294672 received exception java.io.IOException: Connection reset by peer
```

The exception class and reset status remain visible and distinct from T22.
Block IDs vary and are erased.

### T24 - Pending replication timeout

```text
PendingReplicationMonitor timed out block blk_-6572930889846498614
PendingReplicationMonitor timed out block blk_5390605555590308923
```

All three observations are WARN from the pending-replication monitor. The
timeout event is preserved; block identities are not.

### T25 - Change block-file offsets

```text
Changing block file offset of block blk_2928690555251770634 from 0 to 53280768 meta file offset to 416263
Changing block file offset of block blk_4241467193520768333 from 0 to 30867456 meta file offset to 241159
```

The operation stays fixed, but all three numeric fields are replaced. The
offsets (including 53,280,768 versus 30,867,456) describe materially different
positions; retain them and their field roles.

### T26 - PacketResponder interrupted I/O

```text
PacketResponder blk_6927779584286861697 1 Exception java.io.InterruptedIOException: Interruped while waiting for IO on channel java.nio.channels.SocketChannel[connected local=/10.251.107.50:40458 remote=/10.251.126.5:50010]. 47057 millis timeout left.
PacketResponder blk_6927779584286861697 2 Exception java.io.InterruptedIOException: Interruped while waiting for IO on channel java.nio.channels.SocketChannel[connected local=/10.251.70.112:45549 remote=/10.251.107.50:50010]. 107554 millis timeout left.
```

The block ID is the same, but responder numbers (1 and 2), local endpoint,
ephemeral port, and timeout (47,057 versus 107,554 milliseconds) differ. The
exception class is stable; responder identity and connection/timing context
may distinguish operational events. Their precise semantics require
authoritative HDFS documentation.

## Normalization Rule Evaluation

These classifications concern the current sample and current global rules;
they are not claims that a token is always useful or always safe in every
context.

| Rule (applied in this order) | Classification | Evidence and consequence | Phase 4 direction |
|---|---|---|---|
| IPv4-like address, optional leading slash -> `<IP>` | **CONDITIONAL** | Source and destination positions remain in template text, but host identity is lost. | Extract endpoint roles and retain addresses as strings; only mask in a derived template when those fields remain available. |
| One-to-five digits after `:` -> `<PORT>` | **CONDITIONAL** | Examples distinguish ephemeral ports such as 54,672 / 33,591 from service port 50,010. | Parse ports with endpoint context and retain them. Do not apply a position-blind replacement. |
| Slash-prefixed path -> `<PATH>` | **UNSAFE** | T05 hides `current` versus `subdir44`; T07 hides job IDs and targets such as `job.xml`, `job.jar`, and `job.split`. | Do not globally collapse paths. Preserve the raw path; extract job ID, extension/basename, and relevant directory components before any context-specific masking. |
| `blk_` plus optional minus and digits -> `<BLOCK_ID>` | **CONDITIONAL** | Most groups differ in block identity; IDs can join receipt, replication, verification, deletion, and error events. | Preserve every extracted ID as a string and keep it available for joins. A placeholder may be used only in a separate event-template view. |
| `job_` identifier -> `<JOB_ID>` | **UNVERIFIED** | The rule is applied after PATH. The 32 normalized templates contain no `<JOB_ID>` token; observed job IDs occur inside paths that PATH consumes first. | Extract job IDs before path handling. Validate the rule on actual standalone job-ID contexts before using it. |
| Remaining signed/integer/decimal/exponent/percent number -> `<NUMBER>` | **UNSAFE** | Sample examples include block sizes, responder values 0-2, file offsets, and timeout milliseconds. | Remove the blanket replacement. Extract numbers with field names/units where justified; otherwise preserve the original token. |
| Literal operation, status, and exception text | **SAFE in current implementation** | The normalizer does not replace words. `Redundant`, `does not belong to any file`, `Connection reset`, and `EOFException` remain distinct. | Keep these literals unchanged; add regression tests for known distinctions. |
| Logger/severity excluded from template key | **CONDITIONAL** | Each flagged template had one logger and severity in this sample, but the normalizer accepts only message text and does not guarantee this for future data. | Keep logger and severity as separate fields and include them in any event-group key unless a reviewed requirement says otherwise. |

The path rule precedes the block-ID and job-ID rules, so IDs embedded within a
matched path are consumed as part of `<PATH>`. The number rule runs last and
can erase values whose role is apparent only from their surrounding text.
These ordering effects must be considered when building a replacement
specification.

## Normalization Specification for Phases 4.2 and 4.3

This is a proposal for the next preprocessing subphases, not an implementation.
It preserves the existing source and normalizer behavior until an approved
change is made.

### Phase 4.2 - Lossless structured extraction

1. Retain `raw_line`, `message`, `line_number`, timestamp text/tokens,
   severity, and logger unchanged.
2. Derive a separate structured view from the message; never overwrite the
   original message.
3. Extract block IDs as strings, preserving occurrence order and duplicates.
4. Extract IP/port endpoints with source/destination or local/remote roles
   where the message syntax provides those roles. Keep IP and port values.
5. Extract job IDs before path processing. Preserve the raw path and, when
   present, its job ID, basename/extension, and meaningful directory context.
6. Preserve numeric values as source strings until their roles are validated.
   Record a field name and unit only where the message context supports it.
7. Keep operation names, action verbs, severity/status words, and exception
   class text verbatim.

### Phase 4.3 - Versioned derived event templates

1. Build a separate, versioned `event_template` from literal operation/status
   text plus structured field placeholders. Keep raw and exact messages
   alongside it.
2. Do not apply blanket path or generic-number normalization. Any masking must
   be scoped to a validated message context and preserve the original value
   as a separate field.
3. Retain `logger` and `severity` in the grouping key or as explicit companion
   dimensions; do not merge on normalized message alone by default.
4. Keep block IDs, job IDs, endpoint addresses/ports, paths, sizes, offsets,
   responder values, and timeouts available as typed or string-valued
   attributes. Do not use anomaly labels.
5. Re-run a collision report on the unchanged sample for each normalizer
   version. Compare template count, occurrence count, original-message
   variants, logger/severity coverage, and representative raw messages.
6. Require domain review for any template where distinct path targets,
   numbers, endpoints, or operation/status terms become indistinguishable.

## Unresolved Questions

- Do `job.xml`, `job.jar`, and `job.split` identify different workload artifact
  types with distinct operational meaning? The path strings differ; their
  HDFS-side semantics were not independently verified.
- Do `current` and `subdirN` paths encode storage volume or placement
  information that should be retained as a feature?
- What exactly does the integer after `PacketResponder` represent in T04 and
  T26? Do not assume it is an ordinal or thread ID without documentation.
- Which numeric values are sizes, offsets, responder identifiers, or timeout
  values in every message family, and what units apply?
- Should endpoint identity be modeled as source/destination, local/remote, or
  another HDFS-specific role for each operation?
- Can templates be grouped across loggers or severities in the full dataset?
  No such cross-component or cross-severity merge was observed in the flagged
  sample groups, but the current normalizer does not prevent it.
- Should future features use all raw identifiers, or derive privacy-/scale-
  appropriate representations while retaining the original values for
  traceability?

## Verification and Evidence

- Sample checksum before inspection:
  `a70f15f42bc91cc82c2d530421795ec60d6058659c3dd9f82fead823863ac624`
- Sample checksum after the streaming inspection: same.
- Sample rows scanned: 300,000.
- Selected-line-number checksum after inspection:
  `fa79741135d4b25e2c10b0cb139ea4a7e535950b483e1a436559f75056554b1e`
- Flagged templates accounted for: 26 of 26. Each streamed occurrence count
  matched `template_collision_report.csv`.
- Existing sample and metadata were not modified. The original source was not
  opened. No application code, parser, normalization implementation, tests,
  database, or previous report was changed.

Evidence: [template collision CSV](../storage/processed/hdfs_v1/quality/template_collision_report.csv),
[top message patterns CSV](../storage/processed/hdfs_v1/profiling/top_message_patterns.csv),
[sampling metadata](../storage/processed/hdfs_v1/hdfs_v1_reservoir_300000_seed_42.metadata.json),
[sampling strategy](./sampling_strategy.md),
[dataset readiness report](./dataset_readiness_report.md), and
[data quality report](./data_quality_report.md). The normalization code is in
[`profiling.py`](../ml_engine/src/log_cluster/analytics/profiling.py).
