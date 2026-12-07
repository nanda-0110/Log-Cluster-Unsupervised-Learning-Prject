"""Deterministic HDFS v1 message tokenization and streaming vocabulary analysis."""

import hashlib
import json
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from log_cluster.analytics._spill_counter import SpillCounter
from log_cluster.features.extraction import FEATURE_SCHEMA_VERSION

TOKENIZER_VERSION = "hdfs_v1_tokenizer_v1"

_TOKEN_PATTERN = re.compile(
    r"(?P<placeholder><[A-Za-z][A-Za-z0-9_]*>)"
    r"|(?P<qualified>[A-Za-z_][A-Za-z0-9_]*(?:[.$][A-Za-z_][A-Za-z0-9_]*)+)"
    r"|(?P<identifier>[A-Za-z_][A-Za-z0-9_]*(?:-[A-Za-z0-9_]+)*)"
    r"|(?P<number>(?<![\w-])[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?%?(?![\w-]))"
    r"|(?P<block_marker>\*)"
)


@dataclass(frozen=True, slots=True)
class TokenOccurrence:
    token: str
    occurrences: int


@dataclass(frozen=True, slots=True)
class TokenDocumentFrequency:
    token: str
    document_frequency: int


@dataclass(frozen=True, slots=True)
class TokenizationExample:
    line_number: int
    normalized_message: str
    tokens: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class MinDocumentFrequencyCount:
    min_document_frequency: int
    terms_retained: int


@dataclass(frozen=True, slots=True)
class MaxDocumentFrequencyCount:
    max_document_fraction: float
    terms_retained: int


@dataclass(frozen=True, slots=True)
class TokenizationAnalysis:
    dataset_sha256: str
    source_line_numbers_sha256: str
    record_count: int
    empty_message_count: int
    total_unigram_occurrences: int
    unique_unigram_count: int
    top_unigrams: tuple[TokenOccurrence, ...]
    rare_token_document_frequency_threshold: int
    rare_token_count: int
    rare_token_examples: tuple[TokenDocumentFrequency, ...]
    min_document_frequency_counts: tuple[MinDocumentFrequencyCount, ...]
    max_document_frequency_counts: tuple[MaxDocumentFrequencyCount, ...]
    high_document_frequency_examples: tuple[TokenDocumentFrequency, ...]
    placeholder_occurrences: tuple[TokenOccurrence, ...]
    total_bigram_occurrences: int
    unique_bigram_count: int
    top_bigrams: tuple[TokenOccurrence, ...]
    example_tokenizations: tuple[TokenizationExample, ...]


def tokenize_normalized_message(normalized_message: str) -> tuple[str, ...]:
    """Return stable tokens without mutating the normalized source string.

    Placeholders are canonicalized to uppercase. Other tokens use Unicode
    case-folding. Dotted/dollar-qualified names and hyphenated path components
    remain atomic; other punctuation separates tokens.
    """
    if not isinstance(normalized_message, str):
        raise TypeError("Tokenization requires a normalized message string.")

    tokens: list[str] = []
    for match in _TOKEN_PATTERN.finditer(normalized_message):
        token = match.group(0)
        if match.lastgroup == "placeholder":
            tokens.append(token.upper())
        else:
            tokens.append(token.casefold())
    return tuple(tokens)


def generate_ngrams(tokens: tuple[str, ...] | list[str], n: int = 2) -> tuple[str, ...]:
    """Generate ordered contiguous n-grams, joining each with one space."""
    if isinstance(tokens, str):
        raise TypeError("N-gram input must be a sequence of tokens, not a string.")
    if not isinstance(n, int) or isinstance(n, bool) or n < 1:
        raise ValueError("N-gram size must be a positive integer.")
    return tuple(
        " ".join(tokens[index : index + n])
        for index in range(max(0, len(tokens) - n + 1))
    )


def analyze_normalized_message_jsonl(
    dataset_path: Path,
    expected_sha256: str,
    expected_record_count: int,
    *,
    expected_source_line_sha256: str | None = None,
    counter_unique_limit: int = 8192,
    top_count: int = 20,
    rare_document_frequency: int = 1,
    rare_example_count: int = 20,
    example_count: int = 5,
) -> TokenizationAnalysis:
    """Inspect token frequencies from canonical JSONL using disk-spilled counts.

    This reports exact occurrence/document-frequency summaries. It does not
    select or persist a training vocabulary and does not fit TF-IDF.
    """
    _validate_analysis_parameters(
        expected_record_count,
        counter_unique_limit,
        top_count,
        rare_document_frequency,
        rare_example_count,
        example_count,
    )
    dataset_path = dataset_path.resolve()
    before_sha256, _ = _sha256_file(dataset_path)
    if before_sha256 != expected_sha256:
        raise ValueError(
            "Processed dataset checksum does not match metadata: "
            f"expected {expected_sha256}, got {before_sha256}."
        )

    total_records = 0
    empty_messages = 0
    previous_line_number = 0
    source_line_digest = hashlib.sha256()
    examples: list[TokenizationExample] = []
    example_messages: set[str] = set()

    with tempfile.TemporaryDirectory(prefix="hdfs-tokenization-analysis-") as work_name:
        work_dir = Path(work_name)
        occurrence_counter = SpillCounter(work_dir, "unigrams", counter_unique_limit)
        document_counter = SpillCounter(work_dir, "unigram-documents", counter_unique_limit)
        bigram_counter = SpillCounter(work_dir, "bigrams", counter_unique_limit)
        dataset_digest = hashlib.sha256()

        with dataset_path.open("rb") as dataset:
            for record_index, raw_record in enumerate(dataset, start=1):
                if not raw_record.strip():
                    raise ValueError(f"Blank processed JSONL row at row {record_index}.")
                dataset_digest.update(raw_record)
                record = _decode_json_record(raw_record, record_index)
                normalized_message, line_number = _get_message_and_line(record, record_index)
                if record.get("schema_version") != FEATURE_SCHEMA_VERSION:
                    raise ValueError(
                        f"Unexpected feature schema version at row {record_index}."
                    )
                if line_number <= previous_line_number:
                    raise ValueError(
                        f"Source line numbers are duplicated or reordered at row {record_index}."
                    )
                previous_line_number = line_number
                source_line_digest.update(f"{line_number}\n".encode("ascii"))

                tokens = tokenize_normalized_message(normalized_message)
                if not tokens:
                    empty_messages += 1
                for token in tokens:
                    occurrence_counter.add(token)
                for token in sorted(set(tokens)):
                    document_counter.add(token)
                bigrams = generate_ngrams(tokens)
                for bigram in bigrams:
                    bigram_counter.add(bigram)

                if (
                    len(examples) < example_count
                    and normalized_message not in example_messages
                ):
                    examples.append(
                        TokenizationExample(
                            line_number=line_number,
                            normalized_message=normalized_message,
                            tokens=tokens,
                        )
                    )
                    example_messages.add(normalized_message)
                total_records += 1

        stream_sha256 = dataset_digest.hexdigest()
        if stream_sha256 != expected_sha256:
            raise ValueError("Processed dataset changed during tokenization analysis.")
        if total_records != expected_record_count:
            raise ValueError(
                f"Processed record count mismatch: expected {expected_record_count}, "
                f"got {total_records}."
            )

        total_unigrams, _, top_unigrams, placeholder_occurrences = (
            _summarize_occurrences(occurrence_counter, top_count)
        )
        total_bigrams, bigram_counter_unique_count, top_bigrams, _ = (
            _summarize_occurrences(bigram_counter, top_count)
        )
        (
            unique_unigrams,
            rare_count,
            rare_examples,
            min_df_counts,
            max_df_counts,
            high_df_examples,
        ) = _summarize_document_frequencies(
            document_counter,
            total_records,
            rare_document_frequency,
            rare_example_count,
        )
    after_sha256, _ = _sha256_file(dataset_path)
    if after_sha256 != before_sha256:
        raise ValueError("Processed dataset checksum changed during tokenization analysis.")
    line_numbers_sha256 = source_line_digest.hexdigest()
    if (
        expected_source_line_sha256 is not None
        and line_numbers_sha256 != expected_source_line_sha256
    ):
        raise ValueError("Source line number hash does not match processed metadata.")

    return TokenizationAnalysis(
        dataset_sha256=stream_sha256,
        source_line_numbers_sha256=line_numbers_sha256,
        record_count=total_records,
        empty_message_count=empty_messages,
        total_unigram_occurrences=total_unigrams,
        unique_unigram_count=unique_unigrams,
        top_unigrams=top_unigrams,
        rare_token_document_frequency_threshold=rare_document_frequency,
        rare_token_count=rare_count,
        rare_token_examples=rare_examples,
        min_document_frequency_counts=min_df_counts,
        max_document_frequency_counts=max_df_counts,
        high_document_frequency_examples=high_df_examples,
        placeholder_occurrences=placeholder_occurrences,
        total_bigram_occurrences=total_bigrams,
        unique_bigram_count=bigram_counter_unique_count,
        top_bigrams=top_bigrams,
        example_tokenizations=tuple(examples),
    )


def _summarize_occurrences(
    counter: SpillCounter,
    top_count: int,
) -> tuple[
    int,
    int,
    tuple[TokenOccurrence, ...],
    tuple[TokenOccurrence, ...],
]:
    total = 0
    unique_count = 0
    top: list[TokenOccurrence] = []
    placeholders: list[TokenOccurrence] = []
    for token, count in counter.aggregated():
        unique_count += 1
        total += count
        if _is_placeholder(token):
            placeholders.append(TokenOccurrence(token, count))
        candidate = TokenOccurrence(token, count)
        if len(top) < top_count or _ranks_ahead(candidate, top[-1]):
            top.append(candidate)
            top.sort(key=lambda item: (-item.occurrences, item.token))
            del top[top_count:]
    placeholders.sort(key=lambda item: (-item.occurrences, item.token))
    return total, unique_count, tuple(top), tuple(placeholders)


def _summarize_document_frequencies(
    counter: SpillCounter,
    record_count: int,
    rare_threshold: int,
    rare_example_count: int,
) -> tuple[
    int,
    int,
    tuple[TokenDocumentFrequency, ...],
    tuple[MinDocumentFrequencyCount, ...],
    tuple[MaxDocumentFrequencyCount, ...],
    tuple[TokenDocumentFrequency, ...],
]:
    min_thresholds = (1, 2, 5, 10)
    max_fractions = (0.90, 0.95, 0.98, 1.0)
    min_counts = {threshold: 0 for threshold in min_thresholds}
    max_counts = {fraction: 0 for fraction in max_fractions}
    unique_count = 0
    rare_count = 0
    rare_examples: list[TokenDocumentFrequency] = []
    high_df_examples: list[TokenDocumentFrequency] = []

    for token, document_frequency in counter.aggregated():
        unique_count += 1
        for threshold in min_thresholds:
            if document_frequency >= threshold:
                min_counts[threshold] += 1
        for fraction in max_fractions:
            if document_frequency <= fraction * record_count:
                max_counts[fraction] += 1
        if (
            document_frequency > max_fractions[0] * record_count
            and len(high_df_examples) < rare_example_count
        ):
            high_df_examples.append(
                TokenDocumentFrequency(token, document_frequency)
            )
        if document_frequency <= rare_threshold:
            rare_count += 1
            if len(rare_examples) < rare_example_count:
                rare_examples.append(
                    TokenDocumentFrequency(token, document_frequency)
                )

    return (
        unique_count,
        rare_count,
        tuple(rare_examples),
        tuple(
            MinDocumentFrequencyCount(threshold, min_counts[threshold])
            for threshold in min_thresholds
        ),
        tuple(
            MaxDocumentFrequencyCount(fraction, max_counts[fraction])
            for fraction in max_fractions
        ),
        tuple(high_df_examples),
    )


def _ranks_ahead(candidate: TokenOccurrence, last: TokenOccurrence) -> bool:
    return candidate.occurrences > last.occurrences or (
        candidate.occurrences == last.occurrences and candidate.token < last.token
    )


def _is_placeholder(token: str) -> bool:
    return token.startswith("<") and token.endswith(">")


def _decode_json_record(raw_record: bytes, record_index: int) -> dict[str, Any]:
    try:
        value = json.loads(raw_record)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError(f"Processed row {record_index} is not valid UTF-8 JSON.") from error
    if not isinstance(value, dict):
        raise ValueError(f"Processed row {record_index} must be a JSON object.")
    return value


def _get_message_and_line(
    record: dict[str, Any],
    record_index: int,
) -> tuple[str, int]:
    text = record.get("text")
    source = record.get("source")
    if not isinstance(text, dict) or not isinstance(source, dict):
        raise ValueError(f"Processed row {record_index} is missing text/source groups.")
    message = text.get("normalized_message")
    line_number = source.get("line_number")
    if not isinstance(message, str):
        raise ValueError(f"Processed row {record_index} has no normalized message string.")
    if (
        not isinstance(line_number, int)
        or isinstance(line_number, bool)
        or line_number < 1
    ):
        raise ValueError(f"Processed row {record_index} has an invalid source line number.")
    return message, line_number


def _validate_analysis_parameters(
    expected_record_count: int,
    counter_unique_limit: int,
    top_count: int,
    rare_document_frequency: int,
    rare_example_count: int,
    example_count: int,
) -> None:
    for name, value in (
        ("expected_record_count", expected_record_count),
        ("counter_unique_limit", counter_unique_limit),
        ("top_count", top_count),
        ("rare_document_frequency", rare_document_frequency),
        ("rare_example_count", rare_example_count),
        ("example_count", example_count),
    ):
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            raise ValueError(f"{name} must be a positive integer.")


def _sha256_file(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size_bytes = 0
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
            size_bytes += len(chunk)
    return digest.hexdigest(), size_bytes
