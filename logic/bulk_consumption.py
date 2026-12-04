"""Pure planning logic for the nightly Bulk Consumption job (Inventory 07).

Layer 3 (pure logic — zero imports from ``actions/`` or adapters):
  1. Validates paired WMS/ERP stock snapshot skew (``<= 300 s``; fail closed if stale).
  2. Quietly skips materials not set up at the consumption location (single count line,
     not an exception).
  3. Applies standing skip-and-report guards: any material with an anomaly (transfer cap
     exceeded, active receipt in flight, open backlog error, non-own stock only, invalid
     quantity, unmapped location) is excluded from BOTH the stock-accuracy transfer plan
     and the goods-issue plan, and recorded for the ``Exceptions — not processed`` section.
  4. Produces deterministic sorted lists of transfer lines and goods-issue lines for
     Layer 4 (``actions/post_bulk_consumption.py``) to execute in ``<= 10``-line documents.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

MAX_SNAPSHOT_SKEW_SECONDS: int = 300
DEFAULT_TRANSFER_QTY_CAP: int = 2500

REASON_QTY_CAP_EXCEEDED = "TRANSFER_QTY_CAP_EXCEEDED"
REASON_RECEIPT_IN_FLIGHT = "ACTIVE_RECEIPT_IN_FLIGHT"
REASON_OPEN_BACKLOG_ERROR = "OPEN_BACKLOG_ERROR"
REASON_NON_OWN_STOCK_ONLY = "NON_OWN_STOCK_ONLY"
REASON_INVALID_QTY = "INVALID_QUANTITY"
REASON_UNMAPPED_LOCATION = "UNMAPPED_LOCATION"
REASON_READBACK_MISMATCH = "READBACK_MISMATCH"
REASON_CHUNK_POST_FAILED = "CHUNK_POST_FAILED"


@dataclass(frozen=True)
class BulkMaterialState:
    """Paired WMS/ERP state for one bulk material at run time."""

    material_id: str
    description: str
    consumption_loc_extended: bool = True
    erp_consumption_qty: float = 0.0
    erp_source_qty: float = 0.0
    wms_consumption_qty: float = 0.0
    wms_source_qty: float = 0.0
    source_sloc: str = "LOC-MAIN"
    consumption_sloc: str = "LOC-CONS"
    has_active_receipt_in_flight: bool = False
    has_open_backlog_error: bool = False
    non_own_stock_only: bool = False
    location_mapped: bool = True


@dataclass(frozen=True)
class BulkTransferLine:
    """One stock-accuracy alignment transfer into the consumption location."""

    material_id: str
    description: str
    from_sloc: str
    to_sloc: str
    qty: int


@dataclass(frozen=True)
class BulkIssueLine:
    """One goods-issue line consuming stock from the consumption location to a cost center."""

    material_id: str
    description: str
    sloc: str
    cost_center: str
    qty: int


@dataclass(frozen=True)
class BulkException:
    """One skipped material recorded in the 'Exceptions — not processed' report section."""

    material_id: str
    description: str
    reason_code: str
    reason: str
    consumption_loc_qty: float
    gap_qty: float


@dataclass(frozen=True)
class BulkConsumptionPlan:
    """Pure planned output before ERP execution."""

    stale_snapshot: bool
    snapshot_skew_seconds: int
    total_bulk_materials: int
    not_extended_count: int
    not_extended_summary_line: str
    transfers: tuple[BulkTransferLine, ...] = field(default_factory=tuple)
    issues: tuple[BulkIssueLine, ...] = field(default_factory=tuple)
    exceptions: tuple[BulkException, ...] = field(default_factory=tuple)


def _is_clean_nonneg_int(val: float) -> bool:
    return val >= 0 and abs(val - round(val)) < 1e-9


def plan_bulk_consumption(
    materials: Sequence[BulkMaterialState],
    *,
    snapshot_skew_seconds: int,
    cost_center: str = "CC-0000",
    transfer_qty_cap: int = DEFAULT_TRANSFER_QTY_CAP,
) -> BulkConsumptionPlan:
    """Pure guard evaluation and transfer/issue planning for bulk materials."""
    skew = int(snapshot_skew_seconds)
    if skew < 0 or skew > MAX_SNAPSHOT_SKEW_SECONDS:
        return BulkConsumptionPlan(
            stale_snapshot=True,
            snapshot_skew_seconds=skew,
            total_bulk_materials=len(materials),
            not_extended_count=0,
            not_extended_summary_line="",
        )

    not_extended_count = 0
    exceptions: list[BulkException] = []
    transfers: list[BulkTransferLine] = []
    issues: list[BulkIssueLine] = []

    for mat in sorted(materials, key=lambda m: m.material_id):
        # Quiet skip for materials not set up at the consumption location (never an exception)
        if not mat.consumption_loc_extended:
            not_extended_count += 1
            continue

        gap = mat.wms_consumption_qty - mat.erp_consumption_qty

        if not mat.location_mapped:
            exceptions.append(
                BulkException(
                    mat.material_id,
                    mat.description,
                    REASON_UNMAPPED_LOCATION,
                    "Warehouse location is not mapped to an ERP storage location.",
                    mat.erp_consumption_qty,
                    gap,
                )
            )
            continue

        if not (
            _is_clean_nonneg_int(mat.erp_consumption_qty)
            and _is_clean_nonneg_int(mat.erp_source_qty)
            and _is_clean_nonneg_int(mat.wms_consumption_qty)
        ):
            exceptions.append(
                BulkException(
                    mat.material_id,
                    mat.description,
                    REASON_INVALID_QTY,
                    "Negative or non-integer stock quantity in snapshot.",
                    mat.erp_consumption_qty,
                    gap,
                )
            )
            continue

        if mat.has_active_receipt_in_flight:
            exceptions.append(
                BulkException(
                    mat.material_id,
                    mat.description,
                    REASON_RECEIPT_IN_FLIGHT,
                    "Active goods receipt in flight; deferred until receipt posts.",
                    mat.erp_consumption_qty,
                    gap,
                )
            )
            continue

        if mat.has_open_backlog_error:
            exceptions.append(
                BulkException(
                    mat.material_id,
                    mat.description,
                    REASON_OPEN_BACKLOG_ERROR,
                    "Open production consumption backlog error exists on this material.",
                    mat.erp_consumption_qty,
                    gap,
                )
            )
            continue

        if mat.non_own_stock_only:
            exceptions.append(
                BulkException(
                    mat.material_id,
                    mat.description,
                    REASON_NON_OWN_STOCK_ONLY,
                    "Only non-own (consignment) stock present at consumption location.",
                    mat.erp_consumption_qty,
                    gap,
                )
            )
            continue

        # Accuracy-alignment transfer into the consumption location (only when source ERP > WMS covers gap)
        transfer_qty = 0
        if gap > 0:
            source_surplus = max(0, int(round(mat.erp_source_qty - mat.wms_source_qty)))
            needed = int(round(gap))
            if needed > transfer_qty_cap:
                exceptions.append(
                    BulkException(
                        mat.material_id,
                        mat.description,
                        REASON_QTY_CAP_EXCEEDED,
                        f"Planned accuracy transfer ({needed:,} EA) exceeds single-line cap ({transfer_qty_cap:,} EA).",
                        mat.erp_consumption_qty,
                        gap,
                    )
                )
                continue
            transfer_qty = min(needed, source_surplus)
            if transfer_qty > 0:
                transfers.append(
                    BulkTransferLine(
                        material_id=mat.material_id,
                        description=mat.description,
                        from_sloc=mat.source_sloc,
                        to_sloc=mat.consumption_sloc,
                        qty=transfer_qty,
                    )
                )

        issue_qty = int(round(mat.erp_consumption_qty)) + transfer_qty
        if issue_qty > 0:
            issues.append(
                BulkIssueLine(
                    material_id=mat.material_id,
                    description=mat.description,
                    sloc=mat.consumption_sloc,
                    cost_center=cost_center,
                    qty=issue_qty,
                )
            )

    return BulkConsumptionPlan(
        stale_snapshot=False,
        snapshot_skew_seconds=skew,
        total_bulk_materials=len(materials),
        not_extended_count=not_extended_count,
        not_extended_summary_line=f"Not extended at consumption location: {not_extended_count} — ignored",
        transfers=tuple(transfers),
        issues=tuple(issues),
        exceptions=tuple(exceptions),
    )
