"""PAD-04 (Warehouse ledger anomalies) & PAD-05 (Cross-module operational anomalies)."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from ai_enhancement.telemetry import record_ai_run


def _parse_dt(raw: Any) -> datetime | None:
    if isinstance(raw, datetime):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            return datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return None
    return None


def detect_warehouse_anomalies(
    *,
    lots: list[dict[str, Any]],
    documents: list[dict[str, Any]] | None = None,
    adjustments: list[dict[str, Any]] | None = None,
    backdate_threshold_hours: float = 48.0,
    session: Session | None = None,
    run_id: str | None = None,
    user_id: int | None = None,
) -> dict[str, Any]:
    """PAD-04: Detect stock imbalance (I-1), heavy backdating, high adjustments, & frequent cancels."""
    docs = documents or []
    adjs = adjustments or []
    alerts: list[dict[str, Any]] = []

    cancelled_by_lot: dict[int, int] = defaultdict(int)
    for d in docs:
        lot_id = int(d.get("lot_id") or 0)
        if str(d.get("status") or "") == "CANCELLED":
            cancelled_by_lot[lot_id] += 1
        occ = _parse_dt(d.get("occurred_at"))
        ent = _parse_dt(d.get("entered_at"))
        if occ and ent:
            lag_hours = (ent - occ).total_seconds() / 3600.0
            if lag_hours > backdate_threshold_hours:
                alerts.append(
                    {
                        "code": "BACKDATED_WAREHOUSE_DOC",
                        "severity": "MEDIUM",
                        "lot_id": lot_id,
                        "doc_code": d.get("code"),
                        "detail": f"Chứng từ {d.get('code')} nhập trễ {lag_hours:.1f} giờ so với thời điểm phát sinh.",
                    }
                )

    for lot_id, cnt in cancelled_by_lot.items():
        if cnt >= 2:
            alerts.append(
                {
                    "code": "FREQUENT_CANCELLED_DRAFTS",
                    "severity": "LOW",
                    "lot_id": lot_id,
                    "detail": f"Lô #{lot_id} có {cnt} phiếu kho bị hủy (CANCELLED) — cần WHS kiểm tra thao tác nhầm.",
                }
            )

    adj_by_lot: dict[int, int] = defaultdict(int)
    rejected_adj_by_lot: dict[int, int] = defaultdict(int)
    for a in adjs:
        lot_id = int(a.get("lot_id") or 0)
        if a.get("status") == "APPROVED":
            adj_by_lot[lot_id] += int(a.get("quantity") or 0)
        elif a.get("status") == "REJECTED":
            rejected_adj_by_lot[lot_id] += 1

    for lot in lots:
        lot_id = int(lot.get("id") or 0)
        lot_code = str(lot.get("code") or f"LOT-{lot_id}")
        lines = lot.get("lines") or lot.get("stock_lines") or []
        total_in = 0
        for ln in lines:
            on_hand = int(ln.get("on_hand") or 0)
            inb = int(ln.get("total_inbound") or ln.get("planned_qty") or 0)
            total_in += max(0, inb)
            if on_hand < 0:
                alerts.append(
                    {
                        "code": "NEGATIVE_STOCK_DETECTED",
                        "severity": "CRITICAL",
                        "lot_id": lot_id,
                        "lot_code": lot_code,
                        "detail": f"Dòng hàng {ln.get('item_code')} âm kho ({on_hand}) — vi phạm I-1!",
                    }
                )
            if "ledger_balance" in ln and int(ln["ledger_balance"]) != on_hand:
                alerts.append(
                    {
                        "code": "LEDGER_BALANCE_MISMATCH",
                        "severity": "CRITICAL",
                        "lot_id": lot_id,
                        "lot_code": lot_code,
                        "detail": f"Bất biến I-1 lệch số dư sổ cái ({ln['ledger_balance']}) vs on_hand ({on_hand}).",
                    }
                )
        if total_in > 0 and adj_by_lot[lot_id] > 0.25 * total_in:
            alerts.append(
                {
                    "code": "HIGH_ADJUSTMENT_RATIO",
                    "severity": "MEDIUM",
                    "lot_id": lot_id,
                    "lot_code": lot_code,
                    "detail": f"Lô {lot_code} có tỷ lệ điều chỉnh tồn kho cao ({adj_by_lot[lot_id]}/{total_in}).",
                }
            )
        if rejected_adj_by_lot[lot_id] >= 2:
            alerts.append(
                {
                    "code": "REPEATED_REJECTED_ADJUSTMENTS",
                    "severity": "MEDIUM",
                    "lot_id": lot_id,
                    "lot_code": lot_code,
                    "detail": f"Lô {lot_code} bị từ chối điều chỉnh tồn kho {rejected_adj_by_lot[lot_id]} lần.",
                }
            )

    if session is not None:
        record_ai_run(
            session,
            requirement_id="PAD-04",
            backend="rule",
            slot="lot.detail.alerts",
            run_id=run_id,
            user_id=user_id,
            masked_input=f"lots={len(lots)} docs={len(docs)} adjs={len(adjs)}",
            output_summary={"anomaly_count": len(alerts)},
        )
    return {
        "anomaly_count": len(alerts),
        "alerts": alerts,
        "blocking_mode": False,  # PAD-04 warns only; Phase 1 rules keep blocking (AGENTS_STAGE2 §3)
    }


def detect_cross_module_anomalies(
    *,
    bookings: list[dict[str, Any]] | None = None,
    orders: list[dict[str, Any]] | None = None,
    trips: list[dict[str, Any]] | None = None,
    rentals: list[dict[str, Any]] | None = None,
    tight_turnaround_minutes: int = 60,
    session: Session | None = None,
    run_id: str | None = None,
    user_id: int | None = None,
) -> dict[str, Any]:
    """PAD-05: Detect cross-module bottlenecks (tight vehicle turnarounds, overdue completed orders, extension conflicts)."""
    bks = bookings or []
    ords = orders or []
    trps = trips or []
    rnts = rentals or []
    alerts: list[dict[str, Any]] = []

    # 1. Tight booking turnarounds per vehicle (BR-09 risk)
    by_vehicle: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for b in bks:
        if b.get("status") in {"HELD", "IN_USE"}:
            by_vehicle[int(b.get("vehicle_id") or 0)].append(b)
    for vid, v_bks in by_vehicle.items():
        sorted_bks = sorted(v_bks, key=lambda x: str(x.get("start_at") or ""))
        for i in range(len(sorted_bks) - 1):
            cur_end = _parse_dt(sorted_bks[i].get("end_at"))
            nxt_start = _parse_dt(sorted_bks[i + 1].get("start_at"))
            if cur_end and nxt_start:
                gap_min = (nxt_start - cur_end).total_seconds() / 60.0
                if 0.0 <= gap_min < tight_turnaround_minutes:
                    pair_trip_ids = [
                        int(bk["transport_trip_id"])
                        for bk in (sorted_bks[i], sorted_bks[i + 1])
                        if bk.get("transport_trip_id")
                    ]
                    alerts.append(
                        {
                            "code": "TIGHT_VEHICLE_TURNAROUND",
                            "severity": "HIGH",
                            "vehicle_id": vid,
                            "trip_ids": pair_trip_ids,
                            "gap_minutes": int(round(gap_min)),
                            "detail": (
                                f"Xe #{vid} có 2 lịch nối tiếp chỉ cách nhau {gap_min:.0f} phút — "
                                "nguy cơ chạm khóa BR-09 nếu chuyến trước trả trễ."
                            ),
                        }
                    )

    # 2. Completed orders still overdue & unpaid (BR-06 + PAY-04 visibility)
    for o in ords:
        if (
            o.get("status") == "COMPLETED"
            and o.get("is_overdue") is True
            and int(o.get("outstanding") or 0) > 0
        ):
            alerts.append(
                {
                    "code": "COMPLETED_UNPAID_OVERDUE",
                    "severity": "HIGH",
                    "order_code": o.get("code"),
                    "outstanding_vnd": int(o.get("outstanding") or 0),
                    "detail": (
                        f"Đơn {o.get('code')} đã COMPLETED nhưng quá hạn thanh toán "
                        f"với dư nợ {int(o.get('outstanding') or 0):,} VNĐ."
                    ),
                }
            )

    # 3. Proposed extensions awaiting DSP conflict resolution / overdue ops flags
    for t in trps:
        if t.get("proposed_end_at"):
            alerts.append(
                {
                    "code": "TRIP_EXTENSION_PENDING_DSP",
                    "severity": "MEDIUM",
                    "trip_code": t.get("code"),
                    "detail": f"Chuyến {t.get('code')} đang có proposed_end_at chờ DSP xử lý trùng lịch.",
                }
            )
        if t.get("has_open_incident") and t.get("is_operational_overdue"):
            alerts.append(
                {
                    "code": "OVERDUE_TRIP_WITH_OPEN_INCIDENT",
                    "severity": "HIGH",
                    "trip_code": t.get("code"),
                    "detail": f"Chuyến {t.get('code')} vừa quá hạn vận hành vừa còn sự cố OPEN.",
                }
            )

    for r in rnts:
        if r.get("is_overdue"):
            alerts.append(
                {
                    "code": "OVERDUE_RENTAL_RETURN",
                    "severity": "HIGH",
                    "rental_code": r.get("code"),
                    "detail": f"Hợp đồng thuê xe {r.get('code')} đang quá hạn trả xe thực tế.",
                }
            )

    if session is not None:
        record_ai_run(
            session,
            requirement_id="PAD-05",
            backend="rule",
            slot="payments.list.risk",
            run_id=run_id,
            user_id=user_id,
            masked_input=f"bookings={len(bks)} orders={len(ords)} trips={len(trps)} rentals={len(rnts)}",
            output_summary={"anomaly_count": len(alerts)},
        )
    return {
        "anomaly_count": len(alerts),
        "alerts": alerts,
        "blocking_mode": False,
    }
