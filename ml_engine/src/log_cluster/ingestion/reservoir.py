"""Streaming Algorithm R sampler for the LogHub HDFS v1 source."""

import argparse
import hashlib
import json
import os
import random
import sys
import tempfile
import time
from collections import Counter
from dataclasses import dataclass, fields
from datetime import UTC, datetime
from pathlib import Path
from typing import BinaryIO, Protocol

from log_cluster.config.paths import (
    DEFAULT_MALFORMED_EXAMPLE_LIMIT,
    DEFAULT_MAX_RECORD_BYTES,
    DEFAULT_PROCESSED_DIR,
    DEFAULT_RANDOM_SEED,
    DEFAULT_SAMPLE_SIZE,
    HDFS_SOURCE_PATH,
)
from log_cluster.parsing.hdfs import (
    MalformedHdfsRecord,
    ParsedHdfsRecord,
    parse_hdfs_line,
)

_OVERSIZED_DRAIN_BYTES = 64 * 1024


class _Digest(Protocol):
    def update(self, data: bytes, /) -> None: ...

    def hexdigest(self) -> str: ...


@dataclass(frozen=True, slots=True)
class SamplingSummary:
    """Stable sampling facts and paths returned to callers."""

    sample_path: Path
    metadata_path: Path
    malformed_report_path: Path
    source_sha256: str
    sample_sha256: str
    selected_line_numbers_sha256: str
    total_physical_lines: int
    valid_records: int
    malformed_records: int
    blank_records: int
    selected_records: int


def sample_hdfs_file(
    source_path: Path = HDFS_SOURCE_PATH,
    output_dir: Path = DEFAULT_PROCESSED_DIR,
    sample_size: int = DEFAULT_SAMPLE_SIZE,
    random_seed: int = DEFAULT_RANDOM_SEED,
    malformed_example_limit: int = DEFAULT_MALFORMED_EXAMPLE_LIMIT,
    max_record_bytes: int = DEFAULT_MAX_RECORD_BYTES,
) -> SamplingSummary:
    """Sample valid HDFS v1 records with Algorithm R and persist deterministic JSONL.

    The source is opened once and read sequentially. Only the reservoir and a bounded
    number of malformed examples are retained in memory. Output record order is by
    original source line number, not reservoir slot.
    """
    _validate_parameters(sample_size, malformed_example_limit, max_record_bytes)

    source_path = source_path.resolve()
    if not source_path.is_file():
        raise FileNotFoundError(f"HDFS source file does not exist: {source_path}")

    output_dir = output_dir.resolve()
    run_name = f"hdfs_v1_reservoir_{sample_size}_seed_{random_seed}"
    sample_path = output_dir / f"{run_name}.jsonl"
    metadata_path = output_dir / f"{run_name}.metadata.json"
    malformed_report_path = output_dir / f"{run_name}.malformed.json"
    output_paths = (sample_path, metadata_path, malformed_report_path)
    if source_path in (path.resolve() for path in output_paths):
        raise ValueError("Sampling outputs must not overwrite the source file.")

    source_stat_before = source_path.stat()
    started_at = datetime.now(UTC)
    started_clock = time.perf_counter()
    rng = random.Random(random_seed)
    reservoir: list[ParsedHdfsRecord] = []
    malformed_examples: list[MalformedHdfsRecord] = []
    malformed_reasons: Counter[str] = Counter()
    source_digest = hashlib.sha256()
    total_physical_lines = 0
    valid_records = 0
    malformed_records = 0
    blank_records = 0

    with source_path.open("rb") as source:
        while True:
            read_result = _read_physical_line(
                source,
                source_digest,
                max_record_bytes=max_record_bytes,
            )
            if read_result is None:
                break

            raw_content, is_oversized = read_result
            total_physical_lines += 1
            parsed = parse_hdfs_line(
                raw_content,
                total_physical_lines,
                max_record_bytes=max_record_bytes,
                is_oversized=is_oversized,
            )

            if parsed is None:
                blank_records += 1
                continue

            if isinstance(parsed, MalformedHdfsRecord):
                malformed_records += 1
                malformed_reasons[parsed.failure_reason] += 1
                if len(malformed_examples) < malformed_example_limit:
                    malformed_examples.append(parsed)
                continue

            valid_records += 1
            if len(reservoir) < sample_size:
                reservoir.append(parsed)
                continue

            if sample_size:
                replacement_index = rng.randrange(valid_records)
                if replacement_index < sample_size:
                    reservoir[replacement_index] = parsed

    source_stat_after = source_path.stat()
    if _source_changed(source_stat_before, source_stat_after):
        raise RuntimeError("The HDFS source changed during sampling; outputs were not written.")

    if total_physical_lines != valid_records + malformed_records + blank_records:
        raise RuntimeError("Sampling counters are inconsistent.")
    if len(reservoir) != min(sample_size, valid_records):
        raise RuntimeError("Reservoir size does not match the valid-record count.")

    reservoir.sort(key=lambda record: record.line_number)
    output_dir.mkdir(parents=True, exist_ok=True)
    sample_temp: Path | None = None
    malformed_temp: Path | None = None
    metadata_temp: Path | None = None

    try:
        sample_temp, sample_sha256, selected_line_numbers_sha256, written_records = (
            _stage_sample(sample_path, reservoir)
        )
        if written_records != len(reservoir):
            raise RuntimeError("Written sample count does not match reservoir size.")

        malformed_report = {
            "source_path": str(source_path),
            "total_physical_lines": total_physical_lines,
            "valid_records": valid_records,
            "malformed_records": malformed_records,
            "blank_records": blank_records,
            "selected_records": len(reservoir),
            "failure_reason_counts": dict(sorted(malformed_reasons.items())),
            "example_limit": malformed_example_limit,
            "examples": [
                _malformed_record_to_dict(example) for example in malformed_examples
            ],
        }
        malformed_temp = _stage_json(malformed_report_path, malformed_report)

        completed_at = datetime.now(UTC)
        duration_seconds = time.perf_counter() - started_clock
        metadata = {
            "source_path": str(source_path),
            "source_size_bytes": source_stat_before.st_size,
            "source_sha256": source_digest.hexdigest(),
            "sample_size_requested": sample_size,
            "sample_size_selected": len(reservoir),
            "random_seed": random_seed,
            "sampling_algorithm": "Algorithm R",
            "total_physical_lines_processed": total_physical_lines,
            "valid_record_count": valid_records,
            "malformed_record_count": malformed_records,
            "blank_record_count": blank_records,
            "selected_record_count": len(reservoir),
            "started_at_utc": started_at.isoformat(),
            "completed_at_utc": completed_at.isoformat(),
            "duration_seconds": round(duration_seconds, 6),
            "python_version": sys.version.split()[0],
            "output_paths": {
                "sample": str(sample_path),
                "metadata": str(metadata_path),
                "malformed_report": str(malformed_report_path),
            },
            "sample_sha256": sample_sha256,
            "selected_line_numbers_sha256": selected_line_numbers_sha256,
            "parser_configuration": {
                "dataset": "LogHub HDFS v1 only",
                "expected_format": (
                    "YYMMDD HHMMSS INTEGER SEVERITY LOGGER: MESSAGE"
                ),
                "encoding": "UTF-8 strict",
                "line_endings": "LF and CRLF accepted; terminator excluded from raw_line",
                "max_record_bytes": max_record_bytes,
                "blank_policy": "Whitespace-only physical lines are counted separately.",
                "malformed_policy": (
                    "Malformed lines are counted, excluded from the reservoir, "
                    "and represented by bounded examples."
                ),
                "timestamp_policy": (
                    "Date and time tokens are preserved separately; no century "
                    "or timezone is inferred."
                ),
                "integer_field_policy": "Preserve the third field as a string.",
                "logger_message_delimiter": (
                    "First ': ' after the fixed date/time/integer/severity prefix."
                ),
                "raw_line_policy": (
                    "UTF-8 decoded line content is preserved without LF/CRLF "
                    "terminators."
                ),
            },
            "malformed_report_path": str(malformed_report_path),
            "malformed_example_count": len(malformed_examples),
        }
        metadata_temp = _stage_json(metadata_path, metadata)

        source_stat_final = source_path.stat()
        if _source_changed(source_stat_before, source_stat_final):
            raise RuntimeError(
                "The HDFS source changed before output publication; outputs were not published."
            )

        os.replace(sample_temp, sample_path)
        sample_temp = None
        os.replace(malformed_temp, malformed_report_path)
        malformed_temp = None
        os.replace(metadata_temp, metadata_path)
        metadata_temp = None
    finally:
        for temporary_path in (sample_temp, malformed_temp, metadata_temp):
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)

    return SamplingSummary(
        sample_path=sample_path,
        metadata_path=metadata_path,
        malformed_report_path=malformed_report_path,
        source_sha256=source_digest.hexdigest(),
        sample_sha256=sample_sha256,
        selected_line_numbers_sha256=selected_line_numbers_sha256,
        total_physical_lines=total_physical_lines,
        valid_records=valid_records,
        malformed_records=malformed_records,
        blank_records=blank_records,
        selected_records=len(reservoir),
    )


def _read_physical_line(
    source: BinaryIO,
    source_digest: _Digest,
    *,
    max_record_bytes: int,
) -> tuple[bytes, bool] | None:
    """Read one line with a bounded buffer and hash all its source bytes."""
    first_chunk = source.readline(max_record_bytes + 2)
    if not first_chunk:
        return None
    source_digest.update(first_chunk)

    if first_chunk.endswith(b"\n"):
        raw_content = first_chunk[:-1]
        if raw_content.endswith(b"\r"):
            raw_content = raw_content[:-1]
        return raw_content, len(raw_content) > max_record_bytes

    if len(first_chunk) <= max_record_bytes:
        return first_chunk, False

    # Drain an overlong physical line in fixed-size chunks without retaining its tail.
    last_chunk = first_chunk
    while not last_chunk.endswith(b"\n"):
        last_chunk = source.readline(_OVERSIZED_DRAIN_BYTES)
        if not last_chunk:
            break
        source_digest.update(last_chunk)

    return first_chunk[:max_record_bytes], True


def _stage_sample(
    target_path: Path,
    reservoir: list[ParsedHdfsRecord],
) -> tuple[Path, str, str, int]:
    """Write sorted JSONL to a sibling temporary file and return streaming hashes."""
    sample_digest = hashlib.sha256()
    line_numbers_digest = hashlib.sha256()
    count = 0
    temporary_path: Path | None = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            prefix=f".{target_path.name}.",
            suffix=".tmp",
            dir=target_path.parent,
            delete=False,
        ) as output:
            temporary_path = Path(output.name)
            record_field_names = tuple(field.name for field in fields(ParsedHdfsRecord))
            for record in reservoir:
                record_data = {
                    field_name: getattr(record, field_name)
                    for field_name in record_field_names
                }
                serialized = (
                    json.dumps(
                        record_data,
                        ensure_ascii=False,
                        separators=(",", ":"),
                        sort_keys=True,
                    )
                    + "\n"
                ).encode("utf-8")
                output.write(serialized)
                sample_digest.update(serialized)
                line_numbers_digest.update(f"{record.line_number}\n".encode("ascii"))
                count += 1
    except Exception:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
        raise

    if temporary_path is None:
        raise RuntimeError("Could not stage sample output.")

    return (
        temporary_path,
        sample_digest.hexdigest(),
        line_numbers_digest.hexdigest(),
        count,
    )


def _stage_json(target_path: Path, payload: dict[str, object]) -> Path:
    """Write JSON to a sibling temporary file for atomic publication."""
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            prefix=f".{target_path.name}.",
            suffix=".tmp",
            dir=target_path.parent,
            delete=False,
        ) as output:
            temporary_path = Path(output.name)
            json.dump(payload, output, ensure_ascii=False, indent=2, sort_keys=True)
            output.write("\n")
    except Exception:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
        raise

    if temporary_path is None:
        raise RuntimeError("Could not stage JSON output.")
    return temporary_path


def _malformed_record_to_dict(record: MalformedHdfsRecord) -> dict[str, object]:
    return {
        "line_number": record.line_number,
        "failure_reason": record.failure_reason,
        "raw_line_excerpt": record.raw_line_excerpt,
        "excerpt_truncated": record.excerpt_truncated,
    }


def _source_changed(before: os.stat_result, after: os.stat_result) -> bool:
    return (
        before.st_size != after.st_size
        or before.st_mtime_ns != after.st_mtime_ns
        or before.st_ctime_ns != after.st_ctime_ns
    )


def _validate_parameters(
    sample_size: int,
    malformed_example_limit: int,
    max_record_bytes: int,
) -> None:
    if sample_size < 0:
        raise ValueError("sample_size must be greater than or equal to zero.")
    if malformed_example_limit < 0:
        raise ValueError("malformed_example_limit must be greater than or equal to zero.")
    if max_record_bytes < 1:
        raise ValueError("max_record_bytes must be greater than zero.")


def main() -> None:
    """Run the sampler from the command line."""
    parser = argparse.ArgumentParser(
        description="Deterministically sample valid LogHub HDFS v1 records."
    )
    parser.add_argument("--source", type=Path, default=HDFS_SOURCE_PATH)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_PROCESSED_DIR)
    parser.add_argument("--sample-size", type=int, default=DEFAULT_SAMPLE_SIZE)
    parser.add_argument("--seed", type=int, default=DEFAULT_RANDOM_SEED)
    parser.add_argument(
        "--malformed-example-limit",
        type=int,
        default=DEFAULT_MALFORMED_EXAMPLE_LIMIT,
    )
    parser.add_argument(
        "--max-record-bytes",
        type=int,
        default=DEFAULT_MAX_RECORD_BYTES,
    )
    arguments = parser.parse_args()

    result = sample_hdfs_file(
        source_path=arguments.source,
        output_dir=arguments.output_dir,
        sample_size=arguments.sample_size,
        random_seed=arguments.seed,
        malformed_example_limit=arguments.malformed_example_limit,
        max_record_bytes=arguments.max_record_bytes,
    )
    print(
        json.dumps(
            {
                "sample_path": str(result.sample_path),
                "metadata_path": str(result.metadata_path),
                "malformed_report_path": str(result.malformed_report_path),
                "source_sha256": result.source_sha256,
                "sample_sha256": result.sample_sha256,
                "selected_line_numbers_sha256": result.selected_line_numbers_sha256,
                "total_physical_lines": result.total_physical_lines,
                "valid_records": result.valid_records,
                "malformed_records": result.malformed_records,
                "blank_records": result.blank_records,
                "selected_records": result.selected_records,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
