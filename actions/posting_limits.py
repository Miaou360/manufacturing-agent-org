"""Shared bundled-ERP posting limit helper (max 10 lines per document).

Every multi-line bundled ERP posting (stock transfers, bulk goods issues, or
backlog-clearing batches) uses this helper so no single ERP document ever
exceeds ``MAX_LINES_PER_BUNDLED_DOC`` lines, read-back verification runs before
each document save, and a single failed chunk never blocks or corrupts the
remaining documents in the same run.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Sequence, TypeVar

T = TypeVar("T")

MAX_LINES_PER_BUNDLED_DOC: int = 10


def clamp_lines_per_doc(requested: int | None = None) -> int:
    """Return a safe per-document line cap in ``[1, MAX_LINES_PER_BUNDLED_DOC]``."""
    if requested is None:
        return MAX_LINES_PER_BUNDLED_DOC
    val = int(requested)
    if val < 1:
        raise ValueError(f"max_lines must be >= 1, got {val}")
    return min(val, MAX_LINES_PER_BUNDLED_DOC)


def chunk_posting_lines(
    lines: Sequence[T],
    *,
    max_lines: int | None = None,
    sort_key: Callable[[T], Any] | None = None,
) -> list[list[T]]:
    """Split ``lines`` stably into document chunks of at most ``<= 10`` lines.

    Example: 21 lines -> 3 chunks of sizes ``[10, 10, 1]``.
    """
    cap = clamp_lines_per_doc(max_lines)
    ordered = sorted(lines, key=sort_key) if sort_key is not None else list(lines)
    return [ordered[i : i + cap] for i in range(0, len(ordered), cap)]


@dataclass(frozen=True)
class ChunkPostResult:
    """Outcome of posting a single bounded ERP document chunk."""

    chunk_index: int
    total_chunks: int
    line_count: int
    ok: bool
    doc_no: str
    readback_ok: bool
    error: str = ""
    lines: tuple[Any, ...] = ()


def execute_chunked_posting(
    lines: Sequence[T],
    *,
    post_chunk_fn: Callable[[int, list[T]], str],
    read_back_fn: Callable[[int, list[T]], tuple[bool, str]] | None = None,
    max_lines: int | None = None,
    sort_key: Callable[[T], Any] | None = None,
) -> list[ChunkPostResult]:
    """Post ``lines`` in ``<= 10``-line chunks with pre-save read-back and failure isolation.

    - Each chunk is read back and verified before ``post_chunk_fn`` saves it.
    - If read-back fails or ``post_chunk_fn`` raises an error, that chunk is
      recorded with ``ok=False`` and execution continues for remaining chunks.
    """
    chunks = chunk_posting_lines(lines, max_lines=max_lines, sort_key=sort_key)
    total = len(chunks)
    outcomes: list[ChunkPostResult] = []
    for idx, chunk in enumerate(chunks, start=1):
        if read_back_fn is not None:
            try:
                rb_ok, rb_detail = read_back_fn(idx, chunk)
            except Exception as exc:
                outcomes.append(
                    ChunkPostResult(
                        chunk_index=idx,
                        total_chunks=total,
                        line_count=len(chunk),
                        ok=False,
                        doc_no="",
                        readback_ok=False,
                        error=f"READBACK_ERROR: {exc}",
                        lines=tuple(chunk),
                    )
                )
                continue
            if not rb_ok:
                outcomes.append(
                    ChunkPostResult(
                        chunk_index=idx,
                        total_chunks=total,
                        line_count=len(chunk),
                        ok=False,
                        doc_no="",
                        readback_ok=False,
                        error=f"READBACK_MISMATCH: {rb_detail}",
                        lines=tuple(chunk),
                    )
                )
                continue
        try:
            doc_no = str(post_chunk_fn(idx, chunk) or "").strip()
            if not doc_no:
                outcomes.append(
                    ChunkPostResult(
                        chunk_index=idx,
                        total_chunks=total,
                        line_count=len(chunk),
                        ok=False,
                        doc_no="",
                        readback_ok=True,
                        error="EMPTY_DOCUMENT_NUMBER",
                        lines=tuple(chunk),
                    )
                )
            else:
                outcomes.append(
                    ChunkPostResult(
                        chunk_index=idx,
                        total_chunks=total,
                        line_count=len(chunk),
                        ok=True,
                        doc_no=doc_no,
                        readback_ok=True,
                        lines=tuple(chunk),
                    )
                )
        except Exception as exc:
            outcomes.append(
                ChunkPostResult(
                    chunk_index=idx,
                    total_chunks=total,
                    line_count=len(chunk),
                    ok=False,
                    doc_no="",
                    readback_ok=True,
                    error=str(exc),
                    lines=tuple(chunk),
                )
            )
    return outcomes
