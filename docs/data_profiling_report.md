# HDFS v1 Sample Data Profiling Report

## Scope and Method

This report profiles **300,000 records** from the existing deterministic HDFS v1 sample only. It does not read the original `HDFS.log`, use anomaly labels, or perform preprocessing or ML.

- Sample: `C:\Users\nanda\Desktop\Log - Cluster\storage\processed\hdfs_v1\hdfs_v1_reservoir_300000_seed_42.jsonl`
- Sample SHA-256: `a70f15f42bc91cc82c2d530421795ec60d6058659c3dd9f82fead823863ac624`
- Seed: 42; algorithm: Algorithm R
- Percentages use the complete sample count unless noted otherwise.

## Severity

| Severity | Count | Percent |
|---|---:|---:|
| INFO | 290,263 | 96.754333% |
| WARN | 9,737 | 3.245667% |

## Top Loggers

| Rank | Logger | Count | Percent |
|---:|---|---:|---:|
| 1 | `dfs.FSNamesystem` | 99,260 | 33.086667% |
| 2 | `dfs.DataNode$PacketResponder` | 91,514 | 30.504667% |
| 3 | `dfs.DataNode$DataXceiver` | 67,791 | 22.597000% |
| 4 | `dfs.FSDataset` | 37,729 | 12.576333% |
| 5 | `dfs.DataBlockScanner` | 3,256 | 1.085333% |
| 6 | `dfs.DataNode$DataTransfer` | 201 | 0.067000% |
| 7 | `dfs.DataNode` | 198 | 0.066000% |
| 8 | `dfs.DataNode$BlockReceiver` | 48 | 0.016000% |
| 9 | `dfs.PendingReplicationBlocks$PendingReplicationMonitor` | 3 | 0.001000% |

## Message Length

Measured in Unicode code points: min **46**, max **261**, mean **92.67079**, median **93.0**.

Linear-interpolated percentiles: P25=75.0, P50=93.0, P75=107.0, P90=122.0, P95=130.0, P99=135.0.

## Timestamp Distribution

Valid timestamp tokens: 300,000; invalid/unparseable: 0. Observed token bounds: `081109 203523` to `081111 111613`.

Temporal buckets use the source `YYMMDD HHMMSS` text directly. No century or timezone is inferred; bounds are lexicographic token bounds, not timezone-aware absolute instants. February 29 is accepted without checking leap-year status because the century is unknown.

Distinct day/hour/minute buckets: 3 / 40 / 2,278.

## Exact Messages and Normalized Templates

There are 299,339 distinct exact message strings and 32 normalized templates. Exact-message counts do not apply normalization.

### Top Exact Messages

| Rank | Count | Percent | Exact message |
|---:|---:|---:|---|
| 1 | 3 | 0.001000% | `10.251.203.166:50010 Served block blk_-4429024033916078099 to /10.251.75.49` |
| 2 | 3 | 0.001000% | `10.251.214.32:50010 Served block blk_-60984323609114697 to /10.251.214.32` |
| 3 | 3 | 0.001000% | `Deleting block blk_-4683893696674750906 file /mnt/hadoop/dfs/data/current/blk_-4683893696674750906` |
| 4 | 2 | 0.000667% | `10.250.10.100:50010 Served block blk_-8637013804973448446 to /10.250.10.100` |
| 5 | 2 | 0.000667% | `10.250.10.100:50010:Got exception while serving blk_1237687308864476993 to /10.250.10.100:` |
| 6 | 2 | 0.000667% | `10.250.10.100:50010:Got exception while serving blk_892838882780537400 to /10.251.39.144:` |
| 7 | 2 | 0.000667% | `10.250.10.144:50010 Served block blk_-9023708487543303901 to /10.251.127.243` |
| 8 | 2 | 0.000667% | `10.250.10.223:50010 Served block blk_-4583352436594010385 to /10.250.10.223` |
| 9 | 2 | 0.000667% | `10.250.10.6:50010:Got exception while serving blk_-5950249832413179417 to /10.250.10.6:` |
| 10 | 2 | 0.000667% | `10.250.11.194:50010 Served block blk_5989120266586999314 to /10.250.11.194` |

### Frequent Normalized Templates

| Rank | Count | Percent | Template |
|---:|---:|---:|---|
| 1 | 46,615 | 15.538333% | `Receiving block <BLOCK_ID> src: <IP>:<PORT> dest: <IP>:<PORT>` |
| 2 | 46,263 | 15.421000% | `BLOCK* NameSystem.addStoredBlock: blockMap updated: <IP>:<PORT> is added to <BLOCK_ID> size <NUMBER>` |
| 3 | 46,030 | 15.343333% | `Received block <BLOCK_ID> of size <NUMBER> from <IP>` |
| 4 | 45,481 | 15.160333% | `PacketResponder <NUMBER> for block <BLOCK_ID> terminating` |
| 5 | 37,574 | 12.524667% | `Deleting block <BLOCK_ID> file <PATH>` |
| 6 | 37,199 | 12.399667% | `BLOCK* NameSystem.delete: <BLOCK_ID> is added to invalidSet of <IP>:<PORT>` |
| 7 | 15,529 | 5.176333% | `BLOCK* NameSystem.allocateBlock: <PATH> <BLOCK_ID>` |
| 8 | 11,352 | 3.784000% | `<IP>:<PORT> Served block <BLOCK_ID> to <IP>` |
| 9 | 9,545 | 3.181667% | `<IP>:<PORT>:Got exception while serving <BLOCK_ID> to <IP>:` |
| 10 | 3,256 | 1.085333% | `Verification succeeded for <BLOCK_ID>` |
| 11 | 206 | 0.068667% | `BLOCK* ask <IP>:<PORT> to replicate <BLOCK_ID> to datanode(s) <IP>:<PORT>` |
| 12 | 200 | 0.066667% | `<IP>:<PORT>:Transmitted block <BLOCK_ID> to <IP>:<PORT>` |
| 13 | 194 | 0.064667% | `<IP>:<PORT> Starting thread to transfer block <BLOCK_ID> to <IP>:<PORT>` |
| 14 | 174 | 0.058000% | `Received block <BLOCK_ID> src: <IP>:<PORT> dest: <IP>:<PORT> of size <NUMBER>` |
| 15 | 155 | 0.051667% | `Unexpected error trying to delete block <BLOCK_ID>. BlockInfo not found in volumeMap.` |
| 16 | 96 | 0.032000% | `writeBlock <BLOCK_ID> received exception java.io.IOException: Could not read from stream` |
| 17 | 40 | 0.013333% | `Receiving empty packet for block <BLOCK_ID>` |
| 18 | 33 | 0.011000% | `BLOCK* NameSystem.addStoredBlock: Redundant addStoredBlock request received for <BLOCK_ID> on <IP>:<PORT> size <NUMBER>` |
| 19 | 29 | 0.009667% | `BLOCK* NameSystem.addStoredBlock: addStoredBlock request received for <BLOCK_ID> on <IP>:<PORT> size <NUMBER> But it does not belong to any file.` |
| 20 | 4 | 0.001333% | `<IP>:<PORT> Starting thread to transfer block <BLOCK_ID> to <IP>:<PORT>, <IP>:<PORT>` |

### Rare and Frequent Event Patterns

A template is rare when its count is **at most 300** (0.1% of the sample, floored with a minimum of 1); otherwise it is frequent.

Rare: 22 templates / 1,156 records. Frequent: 10 templates / 298,844 records.

Examples of rare templates (lowest counts first):

- Count 1: `<IP>:<PORT>:Failed to transfer <BLOCK_ID> to <IP>:<PORT> got java.io.IOException: Connection reset by peer`
- Count 1: `BLOCK* ask <IP>:<PORT> to replicate <BLOCK_ID> to datanode(s) <IP>:<PORT> <IP>:<PORT>`
- Count 1: `Exception in receiveBlock for block <BLOCK_ID> java.io.EOFException`
- Count 1: `Exception in receiveBlock for block <BLOCK_ID> java.io.InterruptedIOException: Interruped while waiting for IO on channel java.nio.channels.SocketChannel[connected local=<IP>:<PORT> remote=<IP>:<PORT>]. <NUMBER> millis timeout left.`
- Count 1: `PacketResponder <BLOCK_ID> <NUMBER> Exception java.io.EOFException`
- Count 1: `writeBlock <BLOCK_ID> received exception java.io.InterruptedIOException: Interruped while waiting for IO on channel java.nio.channels.SocketChannel[connected local=<IP>:<PORT> remote=<IP>:<PORT>]. <NUMBER> millis timeout left.`
- Count 2: `Changing block file offset of block <BLOCK_ID> from <NUMBER> to <NUMBER> meta file offset to <NUMBER>`
- Count 2: `PacketResponder <BLOCK_ID> <NUMBER> Exception java.io.InterruptedIOException: Interruped while waiting for IO on channel java.nio.channels.SocketChannel[connected local=<IP>:<PORT> remote=<IP>:<PORT>]. <NUMBER> millis timeout left.`
- Count 3: `PendingReplicationMonitor timed out block <BLOCK_ID>`
- Count 4: `<IP>:<PORT> Starting thread to transfer block <BLOCK_ID> to <IP>:<PORT>, <IP>:<PORT>`
- Count 4: `Exception in receiveBlock for block <BLOCK_ID> java.io.IOException: Connection reset by peer`
- Count 4: `writeBlock <BLOCK_ID> received exception java.io.EOFException`
- Count 4: `writeBlock <BLOCK_ID> received exception java.io.IOException: Connection reset by peer`
- Count 29: `BLOCK* NameSystem.addStoredBlock: addStoredBlock request received for <BLOCK_ID> on <IP>:<PORT> size <NUMBER> But it does not belong to any file.`
- Count 33: `BLOCK* NameSystem.addStoredBlock: Redundant addStoredBlock request received for <BLOCK_ID> on <IP>:<PORT> size <NUMBER>`
- Count 40: `Receiving empty packet for block <BLOCK_ID>`
- Count 96: `writeBlock <BLOCK_ID> received exception java.io.IOException: Could not read from stream`
- Count 155: `Unexpected error trying to delete block <BLOCK_ID>. BlockInfo not found in volumeMap.`
- Count 174: `Received block <BLOCK_ID> src: <IP>:<PORT> dest: <IP>:<PORT> of size <NUMBER>`
- Count 194: `<IP>:<PORT> Starting thread to transfer block <BLOCK_ID> to <IP>:<PORT>`

## HDFS Block IDs

Records containing block IDs: 300,000 of 300,000; distinct IDs: 233,185; total identifier occurrences: 337,574.

| Rank | Block ID | Occurrences |
|---:|---|---:|
| 1 | `blk_2813981518546746323` | 16 |
| 2 | `blk_-1188252971231200744` | 11 |
| 3 | `blk_-5565789237864300427` | 11 |
| 4 | `blk_-8333455052087360327` | 11 |
| 5 | `blk_5351989758085444015` | 11 |
| 6 | `blk_-4145674605155741075` | 10 |
| 7 | `blk_-5375761801379702192` | 10 |
| 8 | `blk_-5224041993350565248` | 9 |
| 9 | `blk_-5713330496075055232` | 9 |
| 10 | `blk_-9204682504804436825` | 9 |

## Normalization Assumptions and Limitations

- IPv4 address tokens, with an optional leading slash, become <IP>.
- One-to-five-digit values immediately following a colon become <PORT>.
- Slash-prefixed path-like sequences become <PATH>.
- blk_ identifiers with optional minus signs become <BLOCK_ID>.
- job_ identifiers become <JOB_ID>.
- Remaining signed, decimal, exponent, and percent numeric values become <NUMBER>.
- Rules run in that order; original sample messages are never modified.
- IPv4-like strings are recognized lexically; octet ranges are not validated.
- Slash-prefixed path-like text is masked as a whole; path semantics are not verified.
- Similar normalized templates can combine distinct exact messages.
- The uniform reservoir sample may omit rare source patterns and does not provide full-dataset counts.
- Timestamp meanings, century, timezone, and the third log field's semantics remain unverified.

## Outputs

- Structured summary, severity/logger distributions, message patterns, temporal buckets, and block summary are under `storage/processed/hdfs_v1/profiling/`.
- No plots were generated because Matplotlib is not installed in the existing ML-engine environment; no dependency was added.
