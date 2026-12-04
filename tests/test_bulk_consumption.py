"""Unit tests for actions/posting_limits.py and logic/bulk_consumption.py (Inventory 07)."""

from __future__ import annotations

from pathlib import Path

import pytest

from actions.post_bulk_consumption import execute_bulk_consumption
from actions.posting_limits import (
    MAX_LINES_PER_BUNDLED_DOC,
    chunk_posting_lines,
    clamp_lines_per_doc,
    execute_chunked_posting,
)
from logic.bulk_consumption import (
    REASON_CHUNK_POST_FAILED,
    REASON_OPEN_BACKLOG_ERROR,
    REASON_QTY_CAP_EXCEEDED,
    REASON_READBACK_MISMATCH,
    REASON_RECEIPT_IN_FLIGHT,
    BulkMaterialState,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_posting_limits_caps_at_ten_and_splits_21_into_10_10_1() -> None:
    assert MAX_LINES_PER_BUNDLED_DOC == 10
    assert clamp_lines_per_doc(None) == 10
    assert clamp_lines_per_doc(25) == 10
    assert clamp_lines_per_doc(7) == 7
    with pytest.raises(ValueError):
        clamp_lines_per_doc(0)

    items = [f"MAT-{i:04d}" for i in range(1, 22)]
    chunks = chunk_posting_lines(items, max_lines=50)
    assert [len(c) for c in chunks] == [10, 10, 1]
    assert chunks[0][0] == "MAT-0001"
    assert chunks[2][0] == "MAT-0021"


def test_execute_chunked_posting_isolates_readback_and_save_failures() -> None:
    items = [f"MAT-{i:04d}" for i in range(1, 22)]
    posted_chunks: list[int] = []

    def _readback(idx: int, _chunk: list[str]) -> tuple[bool, str]:
        if idx == 2:
            return False, "qty mismatch on row 4"
        return True, "ok"

    def _post(idx: int, _chunk: list[str]) -> str:
        posted_chunks.append(idx)
        return f"DOC-900000{idx:03d}"

    outcomes = execute_chunked_posting(
        items,
        post_chunk_fn=_post,
        read_back_fn=_readback,
        max_lines=10,
    )
    assert len(outcomes) == 3
    assert [o.ok for o in outcomes] == [True, False, True]
    assert posted_chunks == [1, 3]
    assert outcomes[0].doc_no == "DOC-900000001"
    assert outcomes[1].readback_ok is False
    assert "READBACK_MISMATCH" in outcomes[1].error
    assert outcomes[2].doc_no == "DOC-900000003"


def test_bulk_consumption_stale_snapshot_fails_closed() -> None:
    mats = [
        BulkMaterialState(
            material_id="MAT-0001",
            description="Bulk Bolt M6",
            erp_consumption_qty=100,
            wms_consumption_qty=100,
        )
    ]
    report = execute_bulk_consumption(mats, snapshot_skew_seconds=301)
    assert report.status == "STOPPED_STALE_SNAPSHOT"
    assert report.transfer_chunks == []
    assert report.issue_chunks == []


def test_bulk_consumption_21_clean_parts_split_10_10_1_plus_exceptions_and_quiet_not_extended() -> None:
    mats: list[BulkMaterialState] = []
    # 21 clean parts (one also needs an accuracy transfer)
    for i in range(1, 22):
        mats.append(
            BulkMaterialState(
                material_id=f"MAT-{i:04d}",
                description=f"Bulk Fastener {i:02d}",
                erp_consumption_qty=1000,
                erp_source_qty=500 if i == 1 else 0,
                wms_consumption_qty=1200 if i == 1 else 1000,
                wms_source_qty=300 if i == 1 else 0,
            )
        )
    # 3 anomaly parts -> excluded from both transfer and issue, listed in Exceptions
    mats.append(
        BulkMaterialState(
            material_id="MAT-0022",
            description="Bulk Rivet Pin 8mm",
            erp_consumption_qty=5000,
            wms_consumption_qty=5000,
            has_active_receipt_in_flight=True,
        )
    )
    mats.append(
        BulkMaterialState(
            material_id="MAT-0023",
            description="Bulk Spacer Ring 10mm",
            erp_consumption_qty=800,
            wms_consumption_qty=800,
            has_open_backlog_error=True,
        )
    )
    mats.append(
        BulkMaterialState(
            material_id="MAT-0024",
            description="Bulk Clamp Bolt M10",
            erp_consumption_qty=100,
            erp_source_qty=4000,
            wms_consumption_qty=3100,
            wms_source_qty=1000,
        )
    )
    # 2 parts not extended at consumption location -> quiet count only, NOT in exceptions
    for i in (25, 26):
        mats.append(
            BulkMaterialState(
                material_id=f"MAT-{i:04d}",
                description=f"Unextended Bulk Part {i}",
                consumption_loc_extended=False,
            )
        )

    report = execute_bulk_consumption(mats, snapshot_skew_seconds=45, cost_center="CC-0000")

    assert report.status == "OK_WITH_EXCEPTIONS"
    assert report.subject_suffix == "(3 exceptions)"
    assert report.not_extended_count == 2
    assert report.not_extended_summary_line == "Not extended at consumption location: 2 — ignored"

    # 1 transfer for MAT-0001 (200 EA)
    assert len(report.transfer_chunks) == 1
    assert report.transfer_chunks[0].line_count == 1

    # 21 goods-issue lines split 10 / 10 / 1 across 3 documents
    assert [c.line_count for c in report.issue_chunks] == [10, 10, 1]
    assert [c.doc_no for c in report.issue_chunks] == [
        "DOC-900000001",
        "DOC-900000002",
        "DOC-900000003",
    ]
    assert len(report.posted_lines) == 21
    posted_ids = {str(r["material_id"]) for r in report.posted_lines}
    assert "MAT-0022" not in posted_ids
    assert "MAT-0023" not in posted_ids
    assert "MAT-0024" not in posted_ids
    assert "MAT-0025" not in posted_ids

    exc_codes = {e.material_id: e.reason_code for e in report.exceptions}
    assert exc_codes == {
        "MAT-0022": REASON_RECEIPT_IN_FLIGHT,
        "MAT-0023": REASON_OPEN_BACKLOG_ERROR,
        "MAT-0024": REASON_QTY_CAP_EXCEEDED,
    }


def test_bulk_consumption_chunk_failure_adds_exception_and_keeps_other_chunks() -> None:
    mats = [
        BulkMaterialState(
            material_id=f"MAT-{i:04d}",
            description=f"Bulk Item {i:02d}",
            erp_consumption_qty=50,
            wms_consumption_qty=50,
        )
        for i in range(1, 13)
    ]

    def _flaky_issue(idx: int, _chunk) -> str:
        if idx == 1:
            raise RuntimeError("ERP lock timeout")
        return f"DOC-900000{idx:03d}"

    report = execute_bulk_consumption(
        mats,
        snapshot_skew_seconds=20,
        post_issue_chunk_fn=_flaky_issue,
    )
    assert report.status == "OK_WITH_EXCEPTIONS"
    assert len(report.posted_lines) == 2  # chunk 2 (MAT-0011, MAT-0012) still posted
    assert len(report.exceptions) == 10  # chunk 1 lines recorded as exceptions
    assert all(e.reason_code == REASON_CHUNK_POST_FAILED for e in report.exceptions)


def test_sample_bulk_consumption_html_report_present_and_generalized() -> None:
    html_path = REPO_ROOT / "demo" / "reports" / "bulk_consumption_mail.html"
    assert html_path.is_file()
    html = html_path.read_text(encoding="utf-8")
    assert "Exceptions — not processed" in html
    assert "Not extended at consumption location: 4" in html
    assert "DOC-900000001" in html
    assert "CC-0000" in html
    assert "MAT-0001" in html
