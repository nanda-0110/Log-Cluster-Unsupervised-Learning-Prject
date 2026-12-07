# HDFS v1 Dataset Profile

## 1. Scope and Inspection Method

This profile records a bounded inspection of the local LogHub HDFS v1 source file. No sample dataset was created, no parser or ML code was run, and the original file was not modified.

The inspection read up to five physical lines from the beginning, five lines after seeking to the byte midpoint, and the final 65,536 bytes of the file. A separate bounded format check examined up to 12 lines in each of those three regions. The midpoint read discarded the initial partial line after seeking. No sequential full-file scan, full-file load, or checksum calculation was performed.

## 2. Dataset Overview

| Property | Observed value |
|---|---|
| Dataset | LogHub HDFS v1 |
| Supported project dataset | HDFS v1 only |
| Source path | `Data/raw/hdfs/HDFS.log` |
| File exists | Yes |
| File type | Text log, inferred from its content and `.log` extension |
| File size | 1,577,982,906 bytes (about 1.578 GB decimal / 1.470 GiB) |
| HDFS anomaly labels inspected | No |

The original path and contents are to remain unchanged. The inspection did not read or use any anomaly labels.

## 3. File Metadata

Metadata was read immediately before and after the bounded inspection.

| Metadata | Before | After |
|---|---|---|
| Size | 1,577,982,906 bytes | 1,577,982,906 bytes |
| Last modified (UTC) | 2026-11-19 12:09:12.522070 | 2026-11-19 12:09:12.522070 |
| Filesystem creation time (UTC) | 2026-12-02 08:38:12.908389 | 2026-12-02 08:38:12.908389 |
| Windows file attributes | 32 (`Archive`) | 32 (`Archive`) |

Size and modification time matched before and after. No checksum was computed because that would require reading the complete file.

## 4. Observed Log Format

### Likely record shape

The sampled records follow this observed structure:

```text
YYMMDD HHMMSS INTEGER_LEVEL-ID SEVERITY LOGGER: MESSAGE
```

Equivalent field sequence:

```text
date time integer-field severity logger-name colon-space message
```

The first four fields are whitespace-separated in all 36 lines examined by the bounded format check. The remainder contains a logger/component name, a `: ` separator, and a message. The message should be treated as the remainder of the line; it can contain spaces, punctuation, paths, identifiers, and additional colons.

### Timestamp

- **Observed representation:** six digits for the date, one space, then six digits for the time, for example `081109 203518`.
- **Likely interpretation:** `YYMMDD HHMMSS`.
- **Unverified:** the century rule and timezone are not encoded in the observed timestamp. Interpreting `08` as 2008 is consistent with the dataset name/context, but was not established from the bytes inspected.

### Severity

The sampled records include `INFO`. This is an uppercase severity token in the expected position. Other levels may exist elsewhere; this bounded inspection does not establish the set or distribution of levels.

### Integer field

A decimal integer appears after the date and time, with observed values including `143`, `35`, `145`, and `16439`. Existing project documentation calls this a thread/process identifier. The integer representation is directly observed; its precise semantics were not independently verified.

### Logger/component

Observed names include Java/Hadoop-style dotted names and nested-class notation:

- `dfs.DataNode$DataXceiver`
- `dfs.FSNamesystem`
- `dfs.PacketResponder`
- `dfs.DataBlockScanner`

The logger follows the severity and is followed by `: ` in the inspected examples. Dots and `$` are part of the observed logger text.

### Message

The message begins after the first observed logger/message delimiter, `: `. Examples include block-receive and packet-responder events, allocation events, and block verification. Message contents are not safely tokenized by whitespace alone: they include file paths, job identifiers, IP addresses with ports, numeric sizes, and block IDs.

### HDFS block identifiers

Block IDs are present in inspected messages. Observed forms include `blk_-1608999687919862906` and `blk_7860865514556458552`. Preserve identifiers as strings. The observed examples support a `blk_` prefix followed by a signed-looking integer representation, but this inspection does not prove that every block ID has that form.

## 5. Representative Raw Examples

The following are exact lines read from the source; no content has been redacted.

**Beginning:**

```text
081109 203518 143 INFO dfs.DataNode$DataXceiver: Receiving block blk_-1608999687919862906 src: /10.250.19.102:54106 dest: /10.250.19.102:50010
```

**Beginning, allocation event:**

```text
081109 203518 35 INFO dfs.FSNamesystem: BLOCK* NameSystem.allocateBlock: /mnt/hadoop/mapred/system/job_200811092030_0001/job.jar. blk_-1608999687919862906
```

**Middle, block receipt with size and source address:**

```text
081110 224929 16449 INFO dfs.PacketResponder: Received block blk_3830835552410639055 of size 67108864 from /10.251.214.32
```

**End, verification event:**

```text
081111 111628 13 INFO dfs.DataBlockScanner: Verification succeeded for blk_4258862871822415442
```

## 6. Field-Level Explanation

| Field | Example | Observed interpretation | Confidence |
|---|---|---|---|
| Date | `081109` | Six-digit date token; likely `YYMMDD` | Format observed; century unverified |
| Time | `203518` | Six-digit time token; likely `HHMMSS` | Format observed; timezone unverified |
| Integer field | `143` | Decimal integer before severity | Value observed; thread/process meaning unverified |
| Severity | `INFO` | Uppercase level token | Presence and position observed; complete level set unknown |
| Logger/component | `dfs.DataNode$DataXceiver` | Hadoop/Java-style component name | Observed |
| Separator | `: ` | Separates logger from message in examples | Observed |
| Message | `Receiving block ...` | Free-form event text after logger | Observed |
| Block identifier | `blk_-1608999687919862906` | HDFS block token embedded in messages | Examples observed; exhaustive grammar unverified |

## 7. Record Structure and Line Endings

All 36 lines examined by the bounded format check—12 near the beginning, 12 near the midpoint, and 12 near the end—matched the same broad record shape. None was blank. All 36 sampled lines ended in CRLF (`\r\n`). The 65,536-byte tail window contained 516 physical lines and ended with a newline.

No multiline continuation was observed in the sampled examples. This is evidence only about those bounded regions: the inspection did not establish that every physical line in the complete file is an independent record or that every line uses CRLF. A future streaming validation pass should count malformed, blank, and continuation-like lines across the file without loading it into memory.

## 8. Potential Parsing Challenges

- **Short timestamp and century:** `YYMMDD` is ambiguous without an explicit century rule; no timezone is present in the sampled text.
- **Unverified integer semantics:** the third token is numeric, but whether it is a thread ID, process ID, or another sequence value needs confirmation.
- **Variable values in messages:** IP addresses, ports, paths, job IDs, block IDs, sizes, and punctuation appear inline.
- **Colons in messages:** the logger/message separator is `: `, while message text itself can include colons, such as IP address/port pairs and event text. Do not split the entire record at every colon.
- **Logger syntax:** dotted names and `$` nested-class notation appear; restrictive logger token rules could reject valid records.
- **Block ID representation:** examples include an underscore followed by a negative-looking or positive-looking integer. IDs should not be parsed as numeric values.
- **Line endings and truncation:** CRLF was observed in the sampled lines, but file-wide consistency and maximum record length are unknown.
- **Malformed or multiline content:** the spot inspection did not find malformed or continuation lines, but cannot estimate their full-file frequency.
- **Message boundary:** preserving the message remainder after the logger delimiter avoids losing spaces or punctuation.

## 9. Sampling Considerations for Phase 3.2

- Continue to treat the source as a stream; its approximately 1.47 GiB size does not justify loading it into RAM.
- If the agreed next step is deterministic reservoir sampling, apply it to validated records across the complete file rather than taking only the first 300,000 lines.
- Preserve the original physical line number and parsed timestamp with each selected record.
- Record the sampling strategy, fixed seed, source identity, and selected-record count for reproducibility.
- Define whether malformed lines are excluded from the reservoir and count/report them explicitly; do not silently discard them.
- Establish and test the timestamp century/timezone policy and third-field semantics before using these values analytically.
- Keep any future anomaly labels separate from parsing, sample selection, and unsupervised input.
- Do not produce a sample as part of this profile; no sample was generated.

## 10. Documentation Comparison

The existing `docs/ml_pipeline.md` describes an HDFS v1 record as date, time, thread/process identifier, severity, logger/component, and message. The inspected examples support that field order and the presence of the severity and logger. The observed timestamp tokens are specifically six digits plus six digits, the third field is visibly an integer, and the logger/message boundary appears as `: ` in the examples. The name “thread/process identifier” remains an interpretation rather than a verified semantic fact.

`docs/system_architecture.md` identifies the same source path and requires retaining timestamps and source line numbers, consistent with the observed records and the next-step considerations. This inspection adds no evidence about the complete-file record count or format distribution. Existing documentation was not changed during this inspection.

## 11. Known Limitations and Unverified Assumptions

**Observed facts:** the file exists at the expected path; its size and sampled metadata are recorded above; bounded start/middle/end line windows show a repeated field sequence, CRLF line endings in sampled lines, logger/message separators, and HDFS block tokens.

**Not established by this inspection:** total valid-record count, full-file line-ending consistency, malformed-record rate, whether every record occupies exactly one physical line, all severity values, complete logger/block-ID grammars, the timestamp century/timezone, and the semantics of the integer field.

The original file was not fully read, checksummed, sampled, parsed as a whole, or modified. No application code, database schema, or ML pipeline was changed.
