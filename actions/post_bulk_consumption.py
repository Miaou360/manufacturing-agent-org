"""Guarded execution runner for Bulk Consumption (Layer 4 action).

Connects Layer 3 pure planning (``logic.bulk_consumption``) with the shared
``actions.posting_limits`` chunker (``<= 10`` lines per ERP document, pre-save
read-back verification, and per-document failure isolation).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Sequence

from actions.posting_limits import (
    MAX_LINES_PER_BUNDLED_DOC,
    ChunkPostResult,
    execute_chunked_posting,
)
from logic.bulk_consumption import (
    REASON_CHUNK_POST_FAILED,
    REASON_READBACK_MISMATCH,
    BulkException,
    BulkIssueLine,
    BulkMaterialState,
    BulkTransferLine,
    plan_bulk_consumption,
    select_physical_check_bulk_exceptions,
)


@dataclass
class BulkConsumptionReport:
    """Structured output of one nightly Bulk Consumption run."""

    status: str
    subject_suffix: str
    snapshot_skew_seconds: int
    total_bulk_materials: int
    not_extended_count: int
    transfer_chunks: list[ChunkPostResult] = field(default_factory=list)
    issue_chunks: list[ChunkPostResult] = field(default_factory=list)
    exceptions: list[BulkException] = field(default_factory=list)
    next_day_cycle_count_exceptions: list[BulkException] = field(default_factory=list)
    posted_lines: list[dict[str, object]] = field(default_factory=list)
    not_extended_summary_line: str = ""


def execute_bulk_consumption(
    materials: Sequence[BulkMaterialState],
    *,
    snapshot_skew_seconds: int,
    cost_center: str = "CC-0000",
    max_lines_per_doc: int = MAX_LINES_PER_BUNDLED_DOC,
    post_transfer_chunk_fn: Callable[[int, list[BulkTransferLine]], str] | None = None,
    readback_transfer_fn: Callable[[int, list[BulkTransferLine]], tuple[bool, str]] | None = None,
    post_issue_chunk_fn: Callable[[int, list[BulkIssueLine]], str] | None = None,
    readback_issue_fn: Callable[[int, list[BulkIssueLine]], tuple[bool, str]] | None = None,
) -> BulkConsumptionReport:
    """Plan bulk consumption and execute bounded ``<= 10``-line transfers and goods issues."""
    plan = plan_bulk_consumption(
        materials,
        snapshot_skew_seconds=snapshot_skew_seconds,
        cost_center=cost_center,
    )
    if plan.stale_snapshot:
        return BulkConsumptionReport(
            status="STOPPED_STALE_SNAPSHOT",
            subject_suffix="(stale snapshot)",
            snapshot_skew_seconds=plan.snapshot_skew_seconds,
            total_bulk_materials=plan.total_bulk_materials,
            not_extended_count=0,
            not_extended_summary_line="",
        )

    exceptions: list[BulkException] = list(plan.exceptions)
    default_tr_fn: Callable[[int, list[BulkTransferLine]], str] = (
        post_transfer_chunk_fn or (lambda idx, _chunk: f"DOC-800000{idx:03d}")
    )
    default_gi_fn: Callable[[int, list[BulkIssueLine]], str] = (
        post_issue_chunk_fn or (lambda idx, _chunk: f"DOC-900000{idx:03d}")
    )

    transfer_chunks = execute_chunked_posting(
        plan.transfers,
        post_chunk_fn=default_tr_fn,
        read_back_fn=readback_transfer_fn,
        max_lines=max_lines_per_doc,
        sort_key=lambda ln: ln.material_id,
    )

    failed_transfer_mats: set[str] = set()
    for tc in transfer_chunks:
        if not tc.ok:
            reason_code = REASON_READBACK_MISMATCH if not tc.readback_ok else REASON_CHUNK_POST_FAILED
            for ln in tc.lines:
                assert isinstance(ln, BulkTransferLine)
                failed_transfer_mats.add(ln.material_id)
                exceptions.append(
                    BulkException(
                        ln.material_id,
                        ln.description,
                        reason_code,
                        f"Accuracy transfer chunk {tc.chunk_index}/{tc.total_chunks} failed: {tc.error}",
                        float(ln.qty),
                        float(ln.qty),
                    )
                )

    eligible_issues = [ln for ln in plan.issues if ln.material_id not in failed_transfer_mats]
    issue_chunks = execute_chunked_posting(
        eligible_issues,
        post_chunk_fn=default_gi_fn,
        read_back_fn=readback_issue_fn,
        max_lines=max_lines_per_doc,
        sort_key=lambda ln: ln.material_id,
    )

    posted_lines: list[dict[str, object]] = []
    for ic in issue_chunks:
        if ic.ok:
            for ln in ic.lines:
                assert isinstance(ln, BulkIssueLine)
                posted_lines.append(
                    {
                        "material_id": ln.material_id,
                        "description": ln.description,
                        "sloc": ln.sloc,
                        "cost_center": ln.cost_center,
                        "qty": ln.qty,
                        "doc_no": ic.doc_no,
                        "chunk": f"{ic.chunk_index}/{ic.total_chunks}",
                    }
                )
        else:
            reason_code = REASON_READBACK_MISMATCH if not ic.readback_ok else REASON_CHUNK_POST_FAILED
            for ln in ic.lines:
                assert isinstance(ln, BulkIssueLine)
                exceptions.append(
                    BulkException(
                        ln.material_id,
                        ln.description,
                        reason_code,
                        f"Goods-issue chunk {ic.chunk_index}/{ic.total_chunks} failed: {ic.error}",
                        float(ln.qty),
                        0.0,
                    )
                )

    n_exc = len(exceptions)
    status = "OK_WITH_EXCEPTIONS" if n_exc > 0 else "OK"
    suffix = f"({n_exc} exception{'s' if n_exc != 1 else ''})" if n_exc > 0 else ""

    return BulkConsumptionReport(
        status=status,
        subject_suffix=suffix,
        snapshot_skew_seconds=plan.snapshot_skew_seconds,
        total_bulk_materials=plan.total_bulk_materials,
        not_extended_count=plan.not_extended_count,
        transfer_chunks=transfer_chunks,
        issue_chunks=issue_chunks,
        exceptions=exceptions,
        next_day_cycle_count_exceptions=list(select_physical_check_bulk_exceptions(exceptions)),
        posted_lines=posted_lines,
        not_extended_summary_line=plan.not_extended_summary_line,
    )
