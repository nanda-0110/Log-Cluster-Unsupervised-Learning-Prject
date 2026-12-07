"""Exact string counts using bounded memory and temporary sorted runs."""

import heapq
import json
import tempfile
from collections import Counter
from collections.abc import Iterator
from itertools import groupby
from operator import itemgetter
from pathlib import Path


class SpillCounter:
    """Count string values with a bounded in-memory map and sorted disk runs."""

    def __init__(self, work_dir: Path, name: str, unique_limit: int) -> None:
        if unique_limit < 1:
            raise ValueError("unique_limit must be greater than zero.")
        self._work_dir = work_dir
        self._name = name
        self._unique_limit = unique_limit
        self._counts: Counter[str] = Counter()
        self._runs: list[Path] = []

    def add(self, value: str) -> None:
        self._counts[value] += 1
        if len(self._counts) >= self._unique_limit:
            self._flush()

    def aggregated(self) -> Iterator[tuple[str, int]]:
        """Yield exact counts in deterministic lexical order."""
        self._flush()
        run_iterators = [self._iter_run(path) for path in self._runs]
        merged = heapq.merge(*run_iterators, key=itemgetter(0))
        for value, group in groupby(merged, key=itemgetter(0)):
            yield value, sum(count for _, count in group)

    def _flush(self) -> None:
        if not self._counts:
            return
        run_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                newline="\n",
                prefix=f"{self._name}-",
                suffix=".jsonl",
                dir=self._work_dir,
                delete=False,
            ) as output:
                run_path = Path(output.name)
                for value in sorted(self._counts):
                    output.write(
                        json.dumps(
                            [value, self._counts[value]],
                            ensure_ascii=False,
                            separators=(",", ":"),
                        )
                    )
                    output.write("\n")
        except Exception:
            if run_path is not None:
                run_path.unlink(missing_ok=True)
            raise
        if run_path is None:
            raise RuntimeError(f"Could not create {self._name} aggregation run.")
        self._runs.append(run_path)
        self._counts.clear()

    @staticmethod
    def _iter_run(path: Path) -> Iterator[tuple[str, int]]:
        with path.open(encoding="utf-8") as source:
            for line in source:
                value, count = json.loads(line)
                yield value, count
