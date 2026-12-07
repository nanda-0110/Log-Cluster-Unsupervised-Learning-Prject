"""Tests for deterministic sparse HDFS message vectorization."""

from pathlib import Path

import numpy as np
import pytest
from scipy.sparse import csr_matrix, save_npz

from log_cluster.features.vectorization import (
    TfidfConfig,
    _json_sha256,
    _matrix_sha256,
    _numpy_array_sha256,
    _sha256_file,
    _write_json,
    fit_transform_messages,
    load_vectorizer,
    save_vectorizer,
    transform_messages,
    verify_artifact_directory,
)


def test_tokenizer_preserves_placeholders_as_single_features() -> None:
    vectorizer, matrix = fit_transform_messages(
        ["Receiving block <BLOCK_ID> from <IP>:<PORT>"],
        TfidfConfig(min_df=1),
    )

    names = vectorizer.get_feature_names_out()

    assert "<BLOCK_ID>" in names
    assert "<IP>" in names
    assert "<PORT>" in names
    assert "block <BLOCK_ID>" in names
    assert isinstance(matrix, csr_matrix)


def test_unigrams_and_bigrams_are_controlled_by_ngram_range() -> None:
    messages = ["Receiving block <BLOCK_ID>", "Receiving empty packet"]
    unigram_vectorizer, unigram_matrix = fit_transform_messages(
        messages,
        TfidfConfig(ngram_range=(1, 1), min_df=1),
    )
    bigram_vectorizer, bigram_matrix = fit_transform_messages(
        messages,
        TfidfConfig(ngram_range=(1, 2), min_df=1),
    )

    assert "receiving block" not in unigram_vectorizer.vocabulary_
    assert "receiving block" in bigram_vectorizer.vocabulary_
    assert bigram_matrix.shape[1] > unigram_matrix.shape[1]


def test_empty_message_has_an_empty_row_without_dropping_other_rows() -> None:
    _, matrix = fit_transform_messages(
        ["", " \t ", "Receiving block <BLOCK_ID>"],
        TfidfConfig(ngram_range=(1, 1), min_df=1),
    )

    assert matrix.shape[0] == 3
    assert matrix.getnnz(axis=1).tolist() == [0, 0, 3]


def test_vocabulary_limit_is_applied_and_deterministic() -> None:
    config = TfidfConfig(ngram_range=(1, 1), min_df=1, max_features=2)
    messages = ["alpha beta gamma", "alpha beta delta"]

    first_vectorizer, first_matrix = fit_transform_messages(messages, config)
    second_vectorizer, second_matrix = fit_transform_messages(messages, config)

    assert first_matrix.shape[1] == 2
    assert first_vectorizer.vocabulary_ == second_vectorizer.vocabulary_
    assert _matrix_sha256(first_matrix) == _matrix_sha256(second_matrix)
    assert np.array_equal(first_matrix.indptr, second_matrix.indptr)
    assert np.array_equal(first_matrix.indices, second_matrix.indices)
    assert np.array_equal(first_matrix.data, second_matrix.data)


def test_fit_transform_output_stays_sparse_without_dense_conversion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def reject_dense_conversion(*args: object, **kwargs: object) -> None:
        raise AssertionError("Dense conversion is forbidden.")

    monkeypatch.setattr(csr_matrix, "toarray", reject_dense_conversion)
    monkeypatch.setattr(csr_matrix, "todense", reject_dense_conversion)

    _, matrix = fit_transform_messages(
        ["Receiving block <BLOCK_ID>"],
        TfidfConfig(min_df=1),
    )

    assert isinstance(matrix, csr_matrix)
    assert matrix.nnz > 0


def test_feature_names_match_vocabulary_indices() -> None:
    vectorizer, matrix = fit_transform_messages(
        ["Receiving block <BLOCK_ID>", "Receiving empty packet"],
        TfidfConfig(min_df=1),
    )

    feature_names = vectorizer.get_feature_names_out()

    assert len(feature_names) == matrix.shape[1] == len(vectorizer.vocabulary_)
    assert all(
        feature_names[index] == token
        for token, index in vectorizer.vocabulary_.items()
    )


def test_saved_vectorizer_transforms_new_messages_without_refitting(
    tmp_path: Path,
) -> None:
    vectorizer, fitted_matrix = fit_transform_messages(
        ["Receiving block <BLOCK_ID>", "Deleting block <BLOCK_ID>"],
        TfidfConfig(ngram_range=(1, 2), min_df=1),
    )
    vectorizer_path = tmp_path / "vectorizer.joblib"
    save_vectorizer(vectorizer, vectorizer_path)
    restored = load_vectorizer(vectorizer_path)

    transformed = transform_messages(
        restored,
        ["Receiving another block <BLOCK_ID>", "unseen-only-term"],
    )

    assert transformed.shape == (2, fitted_matrix.shape[1])
    assert transformed.getnnz(axis=1).tolist() == [4, 0]
    assert restored.vocabulary_ == vectorizer.vocabulary_


def test_persisted_artifacts_pass_integrity_and_alignment_checks(
    tmp_path: Path,
) -> None:
    vectorizer, matrix = fit_transform_messages(
        ["Receiving block <BLOCK_ID>", "Deleting block <BLOCK_ID>"],
        TfidfConfig(min_df=1),
    )
    artifact_dir = tmp_path / "artifacts"
    artifact_dir.mkdir()
    feature_names = vectorizer.get_feature_names_out().tolist()
    save_vectorizer(vectorizer, artifact_dir / "vectorizer.joblib")

    save_npz(artifact_dir / "tfidf_matrix.npz", matrix, compressed=True)
    _write_json(artifact_dir / "feature_names.json", feature_names)
    _write_json(artifact_dir / "vocabulary.json", vectorizer.vocabulary_)
    source_line_numbers = np.array([10, 20], dtype=np.int64)
    np.save(
        artifact_dir / "source_line_numbers.npy",
        source_line_numbers,
        allow_pickle=False,
    )
    metadata = {
        "matrix": {
            "rows": matrix.shape[0],
            "columns": matrix.shape[1],
            "dtype": str(matrix.dtype),
            "nonzero_elements": matrix.nnz,
            "csr_storage_size_bytes": (
                matrix.data.nbytes + matrix.indices.nbytes + matrix.indptr.nbytes
            ),
            "sha256": _matrix_sha256(matrix),
        },
        "feature_names_sha256": _json_sha256(feature_names),
        "vocabulary_sha256": _json_sha256(feature_names),
        "source_line_numbers_array_sha256": _numpy_array_sha256(source_line_numbers),
    }
    _write_json(artifact_dir / "metadata.json", metadata)
    manifest_names = (
        "tfidf_matrix.npz",
        "vectorizer.joblib",
        "feature_names.json",
        "vocabulary.json",
        "source_line_numbers.npy",
        "metadata.json",
    )
    _write_json(
        artifact_dir / "artifact_manifest.json",
        {
            "files": {
                name: _sha256_file(artifact_dir / name) for name in manifest_names
            }
        },
    )

    assert verify_artifact_directory(artifact_dir) == metadata
