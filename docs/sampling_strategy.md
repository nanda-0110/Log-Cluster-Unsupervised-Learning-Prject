# HDFS v1 Deterministic Sampling Strategy

## Scope

This implementation produces an initial representative sample from the sole
supported source, `Data/raw/hdfs/HDFS.log`. It samples parsed valid physical
records; it does not preprocess text, build features, fit a vectorizer, or cluster
records. The parser accepts the expected HDFS v1 layout described in
[`dataset_profile.md`](dataset_profile.md), but the complete source has not been
proven to follow that layout on every line.

## Algorithm and Selection Probability

The sampler uses Algorithm R, a one-pass reservoir sampling algorithm. For the
first `k` valid records, it fills a reservoir of size `k`. For each subsequent
valid record number `i` (1-based), it draws a uniform integer from `0` through
`i - 1`; if that integer is below `k`, that reservoir slot is replaced. Thus,
when there are `n >= k` valid records, each valid record has probability `k/n`
of selection. No initial segment is privileged. If fewer than `k` valid records
exist, all valid records are retained.

The default requested sample size is 300,000 and the default seed is 42. The
seed initializes Python's `random.Random`; the Python version is recorded in
metadata. Repeating the run with identical source bytes, settings, and Python
runtime yields the same selected records. Sample JSONL and selected-line-number
SHA-256 hashes omit runtime timestamps and can be compared between runs.

## Procedure and Eligibility

1. Read the source in binary mode, sequentially, one physical line at a time.
   LF and CRLF terminators are removed; the source bytes are hashed as they are
   read. A maximum record length bounds line buffers, and an overlong line is
   drained in fixed-size chunks and counted as malformed.
2. Parse using the expected HDFS v1 field order: date token, time token, third
   integer token, severity, then logger and message separated by the first
   `": "` after the fixed prefix. The integer field and all message identifiers
   remain strings. No timestamp century or timezone is inferred.
3. Offer only successfully parsed records to Algorithm R. Each selected output
   retains its original 1-based physical line number, parsed fields, timestamp
   text, and raw line content. Selected records are written in source-line
   order, not reservoir-slot order.
4. Count blank and malformed lines separately. Neither category is eligible for
   the valid-record reservoir. Malformed examples are capped at 10 by default;
   aggregate counts are maintained without retaining every malformed line.
5. Write JSONL, a sampling metadata JSON file, and a bounded malformed-record
   report under `storage/processed/hdfs_v1/`. Output files are staged beside
   their targets and atomically replaced after source-stability checks.

The parser recognizes only the currently defined conservative format. A record
that does not match it is excluded from the sample and reported as malformed;
therefore the sample is representative of valid parsed records, not necessarily
all physical source lines. Metadata includes source size and checksum, requested
and selected counts, seed, algorithm, parser settings, counters, run timestamps,
duration, output paths, and content hashes.

## Resource Use and Complexity

For `n` physical lines and sample capacity `k`, the source scan is O(n) time.
Writing the selected output is O(k), and ordering selected records by original
line number is O(k log k). In-memory record storage is O(k) record objects plus
their raw text (bounded by the configured maximum record length), a bounded
number of malformed examples, and fixed-size I/O buffers. The default maximum
record length is 1 MiB. The full source and full parsed-record collection are
never loaded into memory.

## Limitations

A uniform reservoir sample preserves inclusion probability across valid records,
but it does not preserve temporal ordering as a statistical property; the
emitted records are sorted by source order only for traceability and convenient
downstream processing. Rare patterns can be omitted, especially when they occur
in very few valid records. Temporal statistics computed from this sample must be
identified as sample-based. Full-dataset temporal statistics require a separate
full-source aggregation pass, not an extrapolation from this sample.

The observed record format is based on bounded inspection. The full-file rate of
malformed records, multiline records, unusual severities, and alternate field
forms is not yet known. A syntactically valid line is eligible for sampling but
that does not verify the semantics of its timestamp or third integer field.
