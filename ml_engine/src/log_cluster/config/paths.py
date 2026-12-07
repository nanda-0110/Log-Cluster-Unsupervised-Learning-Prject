"""Default repository paths and reservoir-sampling settings."""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[4]
HDFS_SOURCE_PATH = PROJECT_ROOT / "Data" / "raw" / "hdfs" / "HDFS.log"
DEFAULT_PROCESSED_DIR = PROJECT_ROOT / "storage" / "processed" / "hdfs_v1"
DEFAULT_FINAL_DATASET_DIR = DEFAULT_PROCESSED_DIR / "final"
DEFAULT_SAMPLE_SIZE = 300_000
DEFAULT_RANDOM_SEED = 42
DEFAULT_MAX_RECORD_BYTES = 1_048_576
DEFAULT_MALFORMED_EXAMPLE_LIMIT = 10
DEFAULT_SAMPLE_METADATA_PATH = (
    DEFAULT_PROCESSED_DIR
    / f"hdfs_v1_reservoir_{DEFAULT_SAMPLE_SIZE}_seed_{DEFAULT_RANDOM_SEED}.metadata.json"
)
DEFAULT_FINAL_DATASET_PATH = DEFAULT_FINAL_DATASET_DIR / "processed_dataset.jsonl"
DEFAULT_FINAL_DATASET_METADATA_PATH = (
    DEFAULT_FINAL_DATASET_DIR / "processed_dataset_metadata.json"
)
DEFAULT_FINAL_DATASET_VALIDATION_PATH = (
    DEFAULT_FINAL_DATASET_DIR / "processed_dataset_validation.json"
)
DEFAULT_PROFILE_DIR = DEFAULT_PROCESSED_DIR / "profiling"
DEFAULT_PROFILING_REPORT_PATH = PROJECT_ROOT / "docs" / "data_profiling_report.md"
DEFAULT_QUALITY_DIR = DEFAULT_PROCESSED_DIR / "quality"
DEFAULT_DATA_QUALITY_REPORT_PATH = PROJECT_ROOT / "docs" / "data_quality_report.md"
