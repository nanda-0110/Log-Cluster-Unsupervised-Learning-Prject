"""Verify that the independent ML package modules can be imported."""

from importlib import import_module


def test_package_modules_import() -> None:
    modules = (
        "log_cluster",
        "log_cluster.config",
        "log_cluster.ingestion",
        "log_cluster.parsing",
        "log_cluster.preprocessing",
        "log_cluster.features",
        "log_cluster.reduction",
        "log_cluster.clustering",
        "log_cluster.discovery",
        "log_cluster.evaluation",
        "log_cluster.explainability",
        "log_cluster.analytics",
        "log_cluster.storage",
    )

    for module in modules:
        assert import_module(module) is not None
