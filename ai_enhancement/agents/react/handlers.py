"""Strictly read-only Phase 1 tool handlers for WAA-06 using per-step delegation tokens (D-50, D-53)."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from ai_enhancement.agents.dispatcher import ToolHandler, tool_failure, tool_success
from ai_enhancement.agents.pending_actions import create_pending_action
from ai_enhancement.phase1_client import Phase1ApiClient
from ai_enhancement.rag.service import answer_knowledge_question


def build_waa06_handlers(
    *,
    phase1_client: Phase1ApiClient,
    delegation_token: str | None,
    caller_roles: tuple[str, ...],
    user_id: int,
    run_id: str,
    db: Session | None,
) -> dict[str, ToolHandler]:
    """Bind per-step read-only handlers (never caches delegation_token beyond this step)."""

    def _find_order_by_code(args: dict[str, Any]) -> dict[str, Any]:
        code = str(args["code"]).strip().upper()
        resp = phase1_client.list_orders(
            params={"search": code, "page_size": 5},
            delegation_token=delegation_token,
        )
        items = resp.get("items") or []
        for item in items:
            if str(item.get("code") or "").strip().upper() == code:
                return tool_success(
                    {
                        "found": True,
                        "order_id": int(item["id"]),
                        "code": code,
                        "status": str(item.get("status") or ""),
                    },
                    source="phase1_api",
                )
        return tool_success({"found": False, "code": code}, source="phase1_api")

    def _get_order_balance(args: dict[str, Any]) -> dict[str, Any]:
        order_id = int(args["order_id"])
        order = phase1_client.get_order(order_id, delegation_token=delegation_token)
        # Whitelisted balance fields only (integer VND, no raw customer PII)
        receivable = int(order.get("receivable") or 0)
        collected = int(order.get("collected_total") or 0)
        raw_out = order.get("outstanding")
        outstanding = int(raw_out) if raw_out is not None else max(0, receivable - collected)
        due_date = str(order["due_date"]) if order.get("due_date") else None
        is_overdue = bool(order.get("is_overdue") or order.get("is_payment_overdue"))
        return tool_success(
            {
                "order_id": order_id,
                "code": str(order.get("code") or f"ORD-{order_id:06d}"),
                "status": str(order.get("status") or ""),
                "receivable": receivable,
                "collected_total": collected,
                "outstanding": outstanding,
                "due_date": due_date,
                "is_overdue": is_overdue,
            },
            source="phase1_api",
        )

    def _list_order_surcharges(args: dict[str, Any]) -> dict[str, Any]:
        order_id = int(args["order_id"])
        raw_items = phase1_client.list_order_surcharges(order_id, delegation_token=delegation_token)
        cleaned: list[dict[str, Any]] = []
        approved_total = 0
        for it in raw_items[:30]:
            amt = int(it.get("amount") or 0)
            st = str(it.get("status") or "")
            if st.upper() == "APPROVED":
                approved_total += amt
            cleaned.append(
                {
                    "code": str(it.get("code") or f"SUR-{it.get('id', 0)}"),
                    "status": st,
                    "amount": amt,
                    "kind": str(it.get("surcharge_type") or it.get("kind") or "OTHER"),
                    # Free-text reason stays tagged for observation.py masking + injection check
                    "reason": str(it.get("reason") or ""),
                }
            )
        return tool_success(
            {
                "order_id": order_id,
                "surcharges": cleaned,
                "approved_total": approved_total,
            },
            source="phase1_api",
        )

    def _lookup_policy_rag(args: dict[str, Any]) -> dict[str, Any]:
        qa = answer_knowledge_question(
            question=str(args["question"]),
            roles=list(caller_roles),
            session=db,
            run_id=run_id,
            user_id=user_id,
            slot="agent.investigate",
        )
        return tool_success(
            {
                "sufficient_evidence": bool(qa.get("sufficient_evidence")),
                "citations": list(qa.get("citations") or []),
                "answer": str(qa.get("answer") or ""),
            },
            source="oka-01",
        )

    def _get_dashboard_snapshot(_: dict[str, Any]) -> dict[str, Any]:
        dash = phase1_client.get_dashboard(delegation_token=delegation_token)
        metrics = dash.get("metrics") if isinstance(dash.get("metrics"), dict) else dash
        safe_metrics: dict[str, Any] = {}
        for k, v in (metrics or {}).items():
            if isinstance(v, (int, float, bool, str)):
                safe_metrics[str(k)] = v
        return tool_success({"metrics": safe_metrics}, source="phase1_api")

    def _list_bookings(args: dict[str, Any]) -> dict[str, Any]:
        params: dict[str, Any] = {"page_size": int(args.get("page_size") or 20)}
        if args.get("vehicle_id") is not None:
            params["vehicle_id"] = int(args["vehicle_id"])
        raw = phase1_client.list_bookings(params=params, delegation_token=delegation_token)
        items = raw.get("items") if isinstance(raw, dict) else []
        whitelisted = [
            {
                "id": it.get("id"),
                "vehicle_id": it.get("vehicle_id"),
                "driver_id": it.get("driver_id"),
                "status": it.get("status"),
                "start_at": it.get("start_at"),
                "end_at": it.get("end_at"),
            }
            for it in (items or [])[:30]
        ]
        return tool_success({"bookings": whitelisted}, source="phase1_api")

    def _propose_pending_action(args: dict[str, Any]) -> dict[str, Any]:
        if db is None:
            return tool_failure("db_unavailable", "AI DB session required for pending_action.")
        pa = create_pending_action(
            db,
            run_id=run_id,
            requirement_id="WAA-06",
            user_id=user_id,
            target_method=str(args["target_method"]),
            target_path=str(args["target_path"]),
            payload_json=dict(args["payload_json"]),
            preview=dict(args["preview"]),
        )
        return tool_success(
            {"pending_action_id": pa.id, "status": pa.status},
            source="ai_pending_actions",
        )

    return {
        "find_order_by_code": _find_order_by_code,
        "get_order_balance": _get_order_balance,
        "list_order_surcharges": _list_order_surcharges,
        "lookup_policy_rag": _lookup_policy_rag,
        "get_dashboard_snapshot": _get_dashboard_snapshot,
        "list_bookings": _list_bookings,
        "propose_pending_action": _propose_pending_action,
    }
