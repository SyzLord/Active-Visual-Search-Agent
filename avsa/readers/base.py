"""Reader boundary shared by live backends and offline recordings."""

from contextlib import AbstractContextManager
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
