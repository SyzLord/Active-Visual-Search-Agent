"""Reader boundary shared by live backends and offline recordings."""

from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Protocol, TypedDict


class Word(TypedDict):
    text: str
    box: list[float]
    confidence: float


class OCRLine(TypedDict):
    text: str
    box: list[float]
    confidence: float
    words: list[Word]
    raw_words: list[Word]


@dataclass(frozen=True)
class ReadMetrics:
    backend: str
    status: str
    latency_ms: float
    http_status: int | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None


@dataclass(frozen=True)
class MeasuredRead:
    lines: list[OCRLine]
    metrics: ReadMetrics


class RegionReader(Protocol):
    def recognize(
        self, encoded: bytes, size: tuple[int, int], mode: str = "page"
    ) -> list[OCRLine]:
        """Read one raster and return boxes normalized to that raster."""
        ...


class ReaderRuntime(Protocol):
    identifier: str

    def open(self) -> AbstractContextManager[RegionReader]:
        ...
