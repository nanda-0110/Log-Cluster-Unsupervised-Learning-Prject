# HDFS v1 Tokenization Specification

## Scope and Version

This document defines the deterministic tokenizer for the `text.normalized_message`
field in the canonical HDFS v1 processed dataset. The implementation is
`TOKENIZER_VERSION = hdfs_v1_tokenizer_v1` in
[`tokenization.py`](../ml_engine/src/log_cluster/features/tokenization.py).
It is a text-preparation and vocabulary-inspection component only: it does not
fit TF-IDF, select a training vocabulary, create feature matrices, or change
the processed dataset.

The canonical record remains the source of truth. Tokenization reads only
`text.normalized_message`; it does not tokenize or mutate
`text.original_message`, `text.cleaned_message`, parsed metadata, or source
fields.

## Deterministic Token Rules

`tokenize_normalized_message()` returns an ordered tuple of tokens.

| Input form | Rule | Example |
|---|---|---|
| Recognized placeholder | Keep as one token and uppercase it. | `<BLOCK_ID>` remains `<BLOCK_ID>`; `<ip>` becomes `<IP>`. |
| Dotted or dollar-qualified name | Keep the complete name as one token; case-fold it. | `NameSystem.addStoredBlock` becomes `namesystem.addstoredblock`; `java.io.IOException` becomes `java.io.ioexception`; `DataNode$PacketResponder` becomes `datanode$packetresponder`. |
| Identifier or path component | Keep letters, digits, and underscores together; preserve internal hyphenated suffixes. Case-fold the token. | `_temporary`, `_task_200811092030_0001_m_000005_0`, and `part-00005` remain individual tokens. |
| Numeric value | Preserve the value as text, including an optional sign, decimal/exponent, or trailing percent sign. | `0`, `67108864`, `-12`, and `1.5` remain distinct tokens. |
| `*` | Retain as a token because it occurs in the HDFS `BLOCK*` marker. | `BLOCK*` becomes `block`, `*`. |
| Other punctuation and whitespace | Use as token boundaries and omit from tokens. | Colons and path separators separate adjacent tokens; punctuation is not rewritten into message text. |

Non-placeholder tokens use Python Unicode `casefold()` for consistent casing.
This intentionally turns case-only variants into one token while preserving
operation, exception, file-extension, and numeric distinctions. Tokenization
is a view over the normalized message; the stored message remains unchanged.

### Paths and Qualified Names

Path separators delimit path components rather than replacing them with a
generic path token. Dots and dollar signs inside qualified identifiers remain
part of the token, which also keeps dotted filenames distinct:

```text
/mnt/hadoop/current/subdir44/job.xml
-> mnt, hadoop, current, subdir44, job.xml

/mnt/hadoop/current/subdir44/job.jar
-> mnt, hadoop, current, subdir44, job.jar

/mnt/hadoop/current/subdir44/job.split
-> mnt, hadoop, current, subdir44, job.split
```

`job.xml`, `job.jar`, and `job.split` are not merged. Task and part components
are likewise retained as observed; this tokenizer does not resolve the T07
task/part-path collision question or remove those values.

### Placeholders and Numeric Values

The normalizer has already replaced recognized block IDs, IPv4 addresses,
valid attached ports, and strict job IDs with placeholders. Each placeholder
is a single token, including when adjacent to punctuation. The tokenizer
does not perform additional identifier normalization.

All other numbers are retained. For example, `size 67108864` becomes
`size`, `67108864`; `Changing ... from 0 to 30867456` keeps both offset
values. No blanket numeric replacement or numeric-value filtering occurs.
Values embedded in a path component, such as `part-00005`, stay attached to
that component.

## N-grams

`generate_ngrams(tokens, n=2)` creates contiguous ordered n-grams by joining
the tokens with one space. It does not alter the source tokens. The vocabulary
analysis reports unigrams and bigrams; this helper accepts other positive
sizes for controlled experiments.

Since punctuation is a token boundary and is not itself retained (except `*`),
an n-gram can span punctuation. For example, `<IP>:<PORT>` produces the bigram
`<IP> <PORT>`, and `src: /<IP>` produces `src <IP>`. This preserves local
token order but does not encode the original punctuation in the n-gram.

## Vocabulary Analysis Method

`analyze_normalized_message_jsonl()` reads the canonical JSONL one record at
a time. It validates the dataset SHA-256, feature schema version, record
count, increasing source line numbers, and optional source-line-number hash.
It checks the dataset checksum again after analysis. The function returns
exact counts and bounded examples; it does not write or persist a vocabulary.

Occurrence and document-frequency counts reuse the analytics `SpillCounter`.
Each in-memory counter map spills sorted runs after 8,192 distinct keys.
Temporary runs are removed when analysis finishes. Per-record tokens,
per-record distinct-token sets, configured top terms, and example messages
are held in memory. Temporary disk usage grows with the exact distinct
unigram/document-frequency/bigram counts, and spill-run metadata grows with
the number of flushes; this is bounded-map streaming, not a claim of constant
total memory or disk use. The reported counts include no anomaly labels.

## Results on the Existing Sample

The analysis used the canonical 300,000-record JSONL dataset, not the original
HDFS source. Before and after processing, the sample SHA-256 was
`a70f15f42bc91cc82c2d530421795ec60d6058659c3dd9f82fead823863ac624`.
The processed-dataset SHA-256 before and after was
`d5e6e7e8bcee85631a9a183b6b2d18ea4e62eec3ea784da6ac46dacdfbe1cb3f`.
The selected source-line-number hash matched the recorded value
`fa79741135d4b25e2c10b0cb139ea4a7e535950b483e1a436559f75056554b1e`.
Two complete analysis runs returned identical summaries.

| Measure | Observed |
|---|---:|
| Records processed | 300,000 |
| Empty normalized messages | 0 |
| Unigram occurrences | 2,829,481 |
| Distinct unigrams | 19,183 |
| Bigram occurrences | 2,529,481 |
| Distinct bigrams | 33,883 |
| Distinct unigram + bigram strings before any document-frequency filtering | 53,066 |
| Unigrams with document frequency 1 | 13,661 |

The combined 53,066 count is a count of the observed unigram and bigram
strings, not a fitted vectorizer vocabulary. The analysis did not compute
bigram document frequencies or apply a training `min_df`/`max_df`.

### Frequent Terms and Placeholders

| Unigram | Occurrences |
|---|---:|
| `<BLOCK_ID>` | 337,574 |
| `block` | 287,092 |
| `<IP>` | 266,151 |
| `<PORT>` | 199,224 |
| `to` | 105,559 |
| `*` | 99,260 |
| `size` | 92,529 |
| `67108864` | 86,819 |
| `added` | 83,462 |
| `is` | 83,462 |
| `of` | 83,405 |
| `for` | 48,849 |

Placeholder occurrence counts were `<BLOCK_ID>` 337,574, `<IP>` 266,151,
`<PORT>` 199,224, and `<JOB_ID>` 3. `<SIZE>` was not present in the sample.
`<BLOCK_ID>` occurred in all 300,000 records; `block` occurred in 287,090
records.

Common function words are retained. In these messages, short words help
preserve event relations: observed bigrams include `added to` (83,462),
`is added` (83,462), `from <IP>` (46,030), and `for block` (45,527).
Generic stop-word removal is therefore not the baseline. A reviewed,
message-specific stop-word ablation may be compared later, but must preserve
negation, status, and operation meaning.

### Document-Frequency Sensitivity

These are unigram counts only and are descriptive analysis, not a decision to
build a model vocabulary.

| Candidate threshold | Distinct unigrams meeting the threshold |
|---|---:|
| `min_df >= 1` document | 19,183 |
| `min_df >= 2` documents | 5,522 |
| `min_df >= 5` documents | 1,936 |
| `min_df >= 10` documents | 687 |
| `max_df = 0.90` of documents: terms at or below the threshold | 19,181 |
| `max_df = 0.95` of documents: terms at or below the threshold | 19,181 |
| `max_df = 0.98` of documents: terms at or below the threshold | 19,182 |
| `max_df = 1.00` of documents: terms at or below the threshold | 19,183 |

The two unigram terms above a 0.90 document fraction were `<BLOCK_ID>` (all
records) and `block` (287,090 records). These figures show that `min_df=2`
would remove many sample-singleton unigrams; it could also remove genuinely
rare messages. They do not establish which setting gives better clusters.
The Phase 5.1 `min_df=2`, `max_df=1.0`, and uncapped `max_features` remain
candidate baseline settings only.

### Observed Bigrams

| Bigram | Occurrences |
|---|---:|
| `<IP> <PORT>` | 199,224 |
| `block <BLOCK_ID>` | 187,830 |
| `block *` | 99,260 |
| `size 67108864` | 86,819 |
| `added to` | 83,462 |
| `is added` | 83,462 |
| `<BLOCK_ID> src` | 46,789 |
| `<PORT> dest` | 46,789 |
| `dest <IP>` | 46,789 |
| `src <IP>` | 46,789 |
| `receiving block` | 46,615 |

These counts illustrate both the value and risk of bigrams: local event phrases
are represented, but numeric and placeholder pairs can also become frequent
features. Compare unigram-only and unigram-plus-bigram configurations before
selecting one.

### Representative Actual Tokenizations

```text
BLOCK* NameSystem.addStoredBlock: blockMap updated: <IP>:<PORT> is added to <BLOCK_ID> size 11971
-> block, *, namesystem.addstoredblock, blockmap, updated, <IP>, <PORT>,
   is, added, to, <BLOCK_ID>, size, 11971

Receiving block <BLOCK_ID> src: /<IP>:<PORT> dest: /<IP>:<PORT>
-> receiving, block, <BLOCK_ID>, src, <IP>, <PORT>, dest, <IP>, <PORT>

BLOCK* NameSystem.allocateBlock: /user/root/rand/_temporary/_task_200811092030_0001_m_000005_0/part-00005. <BLOCK_ID>
-> block, *, namesystem.allocateblock, user, root, rand, _temporary,
   _task_200811092030_0001_m_000005_0, part-00005, <BLOCK_ID>
```

The sample's distinct task and part suffixes are deliberately visible in the
tokens. Whether to retain or contextually normalize those components is a
later experiment, not a tokenization decision.

## Vocabulary Design Recommendations and Experiments

1. Compare unigrams with unigrams plus bigrams using the same sample, row
   ordering, and evaluation protocol. Inspect event and exception exemplars,
   not only cluster scores.
2. Keep stop-word removal disabled for the baseline. If tested, use a small,
   reviewed list and verify that negation, status, and operation relations
   remain intact.
3. Compare `min_df` settings such as 1, 2, and 5 against the measured unigram
   counts. Review examples of terms removed at each threshold; do not assume
   rare means irrelevant.
4. Begin with no `max_df` cutoff. If testing a lower value, inspect the exact
   terms removed; `<BLOCK_ID>` and `block` are already above 90% document
   frequency, and their roles differ.
5. Do not set `max_features` from an arbitrary cap. The sample has 19,183
   distinct unigrams and 33,883 distinct bigrams under these tokenizer rules.
   Measure fitting/storage resource requirements and assess cluster stability
   before imposing a vocabulary limit.
6. Preserve numeric values, task/part path components, operation terms, and
   qualified exception names in the baseline. Use controlled, separately
   versioned variants if later evidence supports a context-specific rule.

TF-IDF fitting, vocabulary selection, and matrix generation belong to a later
phase. Standard scikit-learn `TfidfVectorizer` does not support `partial_fit`;
when introduced, fit and persist it on the deterministic initial sample and
use `transform` with that fixed fitted vectorizer for subsequent batches.
