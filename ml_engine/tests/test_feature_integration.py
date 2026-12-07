"""Tests for sparse structured-feature integration with TF-IDF."""

import numpy as np
import pytest
from scipy.sparse import csr_matrix
from sklearn.preprocessing import OneHotEncoder

from log_cluster.features.feature_integration import (
    IntegrationConfig,
    _compose_matrix,
    _fit_structured_blocks,
    _FittedStructuredBlocks,
    _StructuredRows,
    _validate_config,
    encode_categorical_values,
)


def test_missing_categories_are_distinct_from_unseen_categories() -> None:
    categories = ["INFO", None, "WARN"]

    codes, missing_count, unknown_count = encode_categorical_values(
        ["WARN", None, "TRACE"],
        categories,
    )
    encoder = OneHotEncoder(
        categories=[np.arange(len(categories), dtype=np.int32)],
        handle_unknown="ignore",
        sparse_output=True,
        dtype=np.float32,
    )
    encoder.fit(np.array([[0], [1], [2]], dtype=np.int32))
    transformed = encoder.transform(codes.reshape(-1, 1))

    assert codes.tolist() == [2, 1, -1]
    assert missing_count == 1
    assert unknown_count == 1
    assert transformed.getnnz(axis=1).tolist() == [1, 1, 0]


def test_missing_values_absent_from_fit_are_not_counted_as_unknown() -> None:
    codes, missing_count, unknown_count = encode_categorical_values(
        [None, "TRACE"],
        ["INFO", "WARN"],
    )

    assert codes.tolist() == [-1, -1]
    assert missing_count == 1
    assert unknown_count == 1


def test_numeric_features_are_standardized_and_emitted_as_sparse_blocks() -> None:
    rows = _StructuredRows(
        source_line_numbers=np.array([1, 2, 3], dtype=np.int64),
        categorical_codes={"severity": np.array([0, 0, 1], dtype=np.int32)},
        category_values={"severity": ["INFO", "WARN"]},
        numeric_values=np.array(
            [
                [10, 2, 1, 0],
                [20, 4, 1, 1],
                [30, 6, 2, 2],
            ],
            dtype=np.float64,
        ),
        missing_counts={"severity": 0},
        unknown_counts={"severity": 0},
        record_count=3,
    )

    blocks = _fit_structured_blocks(rows)

    assert isinstance(blocks.numeric_matrix, csr_matrix)
    assert blocks.numeric_matrix.shape == (3, 4)
    assert np.allclose(blocks.scaler.mean_, [20, 4, 4 / 3, 1])
    assert np.allclose(blocks.numeric_matrix.toarray().mean(axis=0), 0, atol=1e-7)
    assert blocks.numeric_matrices["message_length"].shape == (3, 1)


def test_sparse_composition_tracks_feature_names_and_applies_weights(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    baseline = csr_matrix(
        np.array([[1.0, 0.0], [0.0, 1.0]], dtype=np.float32)
    )
    categorical = csr_matrix(
        np.array([[1.0, 0.0], [0.0, 1.0]], dtype=np.float32)
    )
    numeric = csr_matrix(
        np.array([[-1.0], [1.0]], dtype=np.float32)
    )
    blocks = _FittedStructuredBlocks(
        categorical_matrices={"severity": categorical},
        categorical_names={"severity": ["structured:severity=INFO", "structured:severity=WARN"]},
        categorical_encoders={},
        category_values={"severity": ["INFO", "WARN"]},
        numeric_matrices={"message_length": numeric},
        numeric_names={"message_length": ["structured:message_length:zscore"]},
        numeric_matrix=numeric,
        numeric_names_all=["structured:message_length:zscore"],
        scaler=None,  # type: ignore[arg-type]
        numeric_distributions={},
    )

    def reject_dense(*args: object, **kwargs: object) -> None:
        raise AssertionError("Full sparse matrix densification is forbidden.")

    monkeypatch.setattr(csr_matrix, "toarray", reject_dense)
    monkeypatch.setattr(csr_matrix, "todense", reject_dense)
    combined, names, block_metrics = _compose_matrix(
        baseline,
        ["first", "second"],
        blocks,
        ("severity",),
        ("message_length",),
        IntegrationConfig(text_weight=1.0, categorical_weight=0.5, numeric_weight=0.25),
    )

    assert isinstance(combined, csr_matrix)
    assert combined.shape == (2, 5)
    assert names == [
        "tfidf:first",
        "tfidf:second",
        "structured:severity=INFO",
        "structured:severity=WARN",
        "structured:message_length:zscore",
    ]
    assert block_metrics["categorical"]["applied_weight"] == 0.5
    assert block_metrics["numeric"]["applied_weight"] == 0.25


@pytest.mark.parametrize(
    "config",
    [
        IntegrationConfig(text_weight=-1.0),
        IntegrationConfig(categorical_weight=float("nan")),
        IntegrationConfig(numeric_weight=float("inf")),
    ],
)
def test_rejects_invalid_block_weights(config: IntegrationConfig) -> None:
    with pytest.raises(ValueError, match="finite nonnegative"):
        _validate_config(config)


def test_default_config_keeps_block_weights_explicit_and_unequal() -> None:
    config = IntegrationConfig()

    assert config.text_weight == 1.0
    assert config.categorical_weight != config.text_weight
    assert config.numeric_weight != config.text_weight
