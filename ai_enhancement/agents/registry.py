"""Fixed tool registry, JSON Schema Draft 2020-12 definitions & workflow allowlists (S5)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str
    description: str
    read_only: bool
    allowed_roles: frozenset[str]
    schema: dict[str, Any]


WORKFLOW_ALLOWLISTS: dict[str, frozenset[str]] = {
    "WAA-01": frozenset(
        {
            "get_request_bundle",
            "list_recent_requests",
            "normalize_request_text",
            "detect_request_duplicates",
            "classify_request_intake",
            "extract_request_fields",
            "lookup_policy_rag",
            "build_clarification_plan",
            "propose_pending_action",
        }
    ),
    "WAA-02": frozenset(
        {
            "get_trip_bundle",
            "find_sop_template",
            "summarize_incident_facts",
            "propose_pending_action",
        }
    ),
    "WAA-03": frozenset(
        {
            "mask_pii_and_guard",
            "classify_complaint",
            "get_order_and_pod_bundle",
            "get_lot_bundle",
            "lookup_policy_rag",
            "draft_complaint_reply",
            "propose_pending_action",
        }
    ),
    "WAA-04": frozenset(
        {
            "scan_order_portfolio",
            "find_order_by_code",
            "get_order_balance",
            "list_bookings",
            "evaluate_change_rules",
            "calculate_surcharge_by_rule",
            "check_schedule_conflict",
            "propose_pending_action",
        }
    ),
    "WAA-05": frozenset(
        {
            "get_dashboard_snapshot",
            "list_reconciliation_records",
            "run_invariant_checks",
            "scan_overdue_orders_fin",
            "scan_fleet_turnaround_dsp",
            "scan_warehouse_ledger_whs",
            "scan_incomplete_requests_sal",
            "check_ai_queue_and_health",
            "persist_idempotent_snapshot",
        }
    ),
    "WAA-06": frozenset(
        {
            "find_order_by_code",
            "get_order_balance",
            "list_order_surcharges",
            "lookup_policy_rag",
            "get_dashboard_snapshot",
            "list_bookings",
            "propose_pending_action",
        }
    ),
}

TOOL_REGISTRY: dict[str, ToolSpec] = {
    "get_request_bundle": ToolSpec(
        name="get_request_bundle",
        description="Read Phase 1 ServiceRequest detail and completeness via /api/v1/requests/{id}.",
        read_only=True,
        allowed_roles=frozenset({"SAL", "MGR"}),
        schema={
            "type": "object",
            "properties": {"request_id": {"type": "integer", "minimum": 1}},
            "required": ["request_id"],
            "additionalProperties": False,
        },
    ),
    "list_recent_requests": ToolSpec(
        name="list_recent_requests",
        description="Read recent ServiceRequests for duplicate comparison.",
        read_only=True,
        allowed_roles=frozenset({"SAL", "MGR"}),
        schema={
            "type": "object",
            "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 100}},
            "additionalProperties": False,
        },
    ),
    "normalize_request_text": ToolSpec(
        name="normalize_request_text",
        description="Run SRI-01 Vietnamese text normalizer preserving IDs/plates/quantities.",
        read_only=True,
        allowed_roles=frozenset({"SAL", "MGR"}),
        schema={
            "type": "object",
            "properties": {"raw_text": {"type": "string", "minLength": 1}},
            "required": ["raw_text"],
            "additionalProperties": False,
        },
    ),
    "detect_request_duplicates": ToolSpec(
        name="detect_request_duplicates",
        description="Run SRI-02 duplicate detector against candidate requests.",
        read_only=True,
        allowed_roles=frozenset({"SAL", "MGR"}),
        schema={
            "type": "object",
            "properties": {"request_id": {"type": "integer", "minimum": 1}},
            "required": ["request_id"],
            "additionalProperties": False,
        },
    ),
    "classify_request_intake": ToolSpec(
        name="classify_request_intake",
        description="Run SRI-03 service/intent/priority classifier.",
        read_only=True,
        allowed_roles=frozenset({"SAL", "MGR"}),
        schema={
            "type": "object",
            "properties": {"raw_text": {"type": "string", "minLength": 1}},
            "required": ["raw_text"],
            "additionalProperties": False,
        },
    ),
    "extract_request_fields": ToolSpec(
        name="extract_request_fields",
        description="Run SRI-04 local deterministic field extractor.",
        read_only=True,
        allowed_roles=frozenset({"SAL", "MGR"}),
        schema={
            "type": "object",
            "properties": {"raw_text": {"type": "string", "minLength": 1}},
            "required": ["raw_text"],
            "additionalProperties": False,
        },
    ),
    "lookup_policy_rag": ToolSpec(
        name="lookup_policy_rag",
        description="Query OKA-01 ACTIVE Knowledge Base with caller roles.",
        read_only=True,
        allowed_roles=frozenset({"SAL", "DSP", "WHS", "FIN", "MGR", "ADM"}),
        schema={
            "type": "object",
            "properties": {"question": {"type": "string", "minLength": 3}},
            "required": ["question"],
            "additionalProperties": False,
        },
    ),
    "build_clarification_plan": ToolSpec(
        name="build_clarification_plan",
        description="Run SRI-05 clarification & SAL handoff summary builder.",
        read_only=True,
        allowed_roles=frozenset({"SAL", "MGR"}),
        schema={
            "type": "object",
            "properties": {"request_id": {"type": "integer", "minimum": 1}},
            "required": ["request_id"],
            "additionalProperties": False,
        },
    ),
    "get_trip_bundle": ToolSpec(
        name="get_trip_bundle",
        description="Read transport trip, milestones, and incidents from Phase 1.",
        read_only=True,
        allowed_roles=frozenset({"DSP", "SAL", "MGR", "WHS"}),
        schema={
            "type": "object",
            "properties": {"trip_id": {"type": "integer", "minimum": 1}},
            "required": ["trip_id"],
            "additionalProperties": False,
        },
    ),
    "find_sop_template": ToolSpec(
        name="find_sop_template",
        description="Run OKA-02 SOP/template finder.",
        read_only=True,
        allowed_roles=frozenset({"SAL", "DSP", "WHS", "FIN", "MGR"}),
        schema={
            "type": "object",
            "properties": {"situation": {"type": "string", "minLength": 3}},
            "required": ["situation"],
            "additionalProperties": False,
        },
    ),
    "summarize_incident_facts": ToolSpec(
        name="summarize_incident_facts",
        description="Run IDP-04 incident summarizer with anti-liability enforcement.",
        read_only=True,
        allowed_roles=frozenset({"DSP", "SAL", "MGR"}),
        schema={
            "type": "object",
            "properties": {"trip_id": {"type": "integer", "minimum": 1}},
            "required": ["trip_id"],
            "additionalProperties": False,
        },
    ),
    "get_dashboard_snapshot": ToolSpec(
        name="get_dashboard_snapshot",
        description="Read Phase 1 role-scoped dashboard snapshot.",
        read_only=True,
        allowed_roles=frozenset({"MGR", "FIN", "WHS", "DSP", "SAL"}),
        schema={"type": "object", "properties": {}, "additionalProperties": False},
    ),
    "list_reconciliation_records": ToolSpec(
        name="list_reconciliation_records",
        description="Read orders, bookings, and lots snapshot for WAA-05 checks.",
        read_only=True,
        allowed_roles=frozenset({"MGR", "FIN", "WHS", "DSP"}),
        schema={"type": "object", "properties": {}, "additionalProperties": False},
    ),
    "run_invariant_checks": ToolSpec(
        name="run_invariant_checks",
        description="Run deterministic I-1..I-6 invariants + PAD-04/05 reconciliation checks.",
        read_only=True,
        allowed_roles=frozenset({"MGR", "FIN", "WHS", "DSP"}),
        schema={"type": "object", "properties": {}, "additionalProperties": False},
    ),
    "propose_pending_action": ToolSpec(
        name="propose_pending_action",
        description="Create A1 pending_action draft in AI DB awaiting human confirmation (never writes Phase 1 DB).",
        read_only=True,
        allowed_roles=frozenset({"SAL", "DSP", "WHS", "FIN", "MGR"}),
        schema={
            "type": "object",
            "properties": {
                "target_method": {"type": "string", "enum": ["POST", "PATCH"]},
                "target_path": {"type": "string", "minLength": 5},
                "payload_json": {"type": "object"},
                "preview": {"type": "object"},
            },
            "required": ["target_method", "target_path", "payload_json", "preview"],
            "additionalProperties": False,
        },
    ),
    "find_order_by_code": ToolSpec(
        name="find_order_by_code",
        description="Look up a Phase 1 order ID and status by exact order code (e.g. ORD-000003).",
        read_only=True,
        allowed_roles=frozenset({"SAL", "FIN", "MGR"}),
        schema={
            "type": "object",
            "properties": {
                "code": {
                    "type": "string",
                    "pattern": r"^ORD-(?:\d{6}|\d{4}-\d{3,6})$",
                }
            },
            "required": ["code"],
            "additionalProperties": False,
        },
    ),
    "get_order_balance": ToolSpec(
        name="get_order_balance",
        description="Read order receivable, collected_total, outstanding (integer VND), due_date, and overdue flag.",
        read_only=True,
        allowed_roles=frozenset({"SAL", "FIN", "MGR"}),
        schema={
            "type": "object",
            "properties": {"order_id": {"type": "integer", "minimum": 1}},
            "required": ["order_id"],
            "additionalProperties": False,
        },
    ),
    "list_order_surcharges": ToolSpec(
        name="list_order_surcharges",
        description="Read surcharges attached to an order (amounts in integer VND, statuses, masked reasons).",
        read_only=True,
        allowed_roles=frozenset({"SAL", "FIN", "MGR"}),
        schema={
            "type": "object",
            "properties": {"order_id": {"type": "integer", "minimum": 1}},
            "required": ["order_id"],
            "additionalProperties": False,
        },
    ),
    "list_bookings": ToolSpec(
        name="list_bookings",
        description="Read vehicle/driver booking schedule records from Phase 1.",
        read_only=True,
        allowed_roles=frozenset({"DSP", "SAL", "MGR"}),
        schema={
            "type": "object",
            "properties": {
                "vehicle_id": {"type": "integer", "minimum": 1},
                "page_size": {"type": "integer", "minimum": 1, "maximum": 50},
            },
            "additionalProperties": False,
        },
    ),
    "mask_pii_and_guard": ToolSpec(
        name="mask_pii_and_guard",
        description="Mask personal data (CCCD, phone, email, names) locally and extract business codes before LLM.",
        read_only=True,
        allowed_roles=frozenset({"SAL", "DSP", "WHS", "FIN", "MGR"}),
        schema={
            "type": "object",
            "properties": {"raw_length": {"type": "integer", "minimum": 0}},
            "additionalProperties": False,
        },
    ),
    "classify_complaint": ToolSpec(
        name="classify_complaint",
        description="Classify complaint topic, service type, urgency, sentiment and escalation flags.",
        read_only=True,
        allowed_roles=frozenset({"SAL", "DSP", "WHS", "FIN", "MGR"}),
        schema={
            "type": "object",
            "properties": {"raw_text": {"type": "string", "minLength": 1}},
            "required": ["raw_text"],
            "additionalProperties": False,
        },
    ),
    "get_order_and_pod_bundle": ToolSpec(
        name="get_order_and_pod_bundle",
        description="Read order, trip timeline and POD attachments from Phase 1.",
        read_only=True,
        allowed_roles=frozenset({"SAL", "DSP", "WHS", "FIN", "MGR"}),
        schema={
            "type": "object",
            "properties": {"order_code": {"type": "string"}},
            "additionalProperties": False,
        },
    ),
    "get_lot_bundle": ToolSpec(
        name="get_lot_bundle",
        description="Read warehouse lot balance and movement documents from Phase 1.",
        read_only=True,
        allowed_roles=frozenset({"SAL", "DSP", "WHS", "FIN", "MGR"}),
        schema={
            "type": "object",
            "properties": {"lot_code": {"type": "string"}},
            "additionalProperties": False,
        },
    ),
    "draft_complaint_reply": ToolSpec(
        name="draft_complaint_reply",
        description="Draft neutral polite Vietnamese complaint reply grounded in verified facts.",
        read_only=True,
        allowed_roles=frozenset({"SAL", "DSP", "WHS", "FIN", "MGR"}),
        schema={
            "type": "object",
            "properties": {"verdict": {"type": "string"}},
            "required": ["verdict"],
            "additionalProperties": False,
        },
    ),
    "scan_order_portfolio": ToolSpec(
        name="scan_order_portfolio",
        description="Scan live orders, balances, trips and bookings to surface operational risks.",
        read_only=True,
        allowed_roles=frozenset({"SAL", "DSP", "WHS", "FIN", "MGR"}),
        schema={"type": "object", "properties": {}, "additionalProperties": False},
    ),
    "evaluate_change_rules": ToolSpec(
        name="evaluate_change_rules",
        description="Check BR-15 immutability, cancellation and due-date rules deterministically.",
        read_only=True,
        allowed_roles=frozenset({"SAL", "DSP", "WHS", "FIN", "MGR"}),
        schema={
            "type": "object",
            "properties": {
                "order_code": {"type": "string"},
                "change_text": {"type": "string"},
            },
            "required": ["order_code", "change_text"],
            "additionalProperties": False,
        },
    ),
    "calculate_surcharge_by_rule": ToolSpec(
        name="calculate_surcharge_by_rule",
        description="Compute integer VND surcharge strictly from company rate rules (never LLM math).",
        read_only=True,
        allowed_roles=frozenset({"SAL", "DSP", "MGR"}),
        schema={
            "type": "object",
            "properties": {"change_text": {"type": "string"}},
            "required": ["change_text"],
            "additionalProperties": False,
        },
    ),
    "check_schedule_conflict": ToolSpec(
        name="check_schedule_conflict",
        description="Verify vehicle/driver schedule interval [start, end) against active bookings (BR-07/09).",
        read_only=True,
        allowed_roles=frozenset({"SAL", "DSP", "MGR"}),
        schema={
            "type": "object",
            "properties": {
                "order_code": {"type": "string"},
                "change_text": {"type": "string"},
            },
            "required": ["order_code", "change_text"],
            "additionalProperties": False,
        },
    ),
    "scan_overdue_orders_fin": ToolSpec(
        name="scan_overdue_orders_fin",
        description="Scan orders for overdue receivables and completed unpaid balances (FIN).",
        read_only=True,
        allowed_roles=frozenset({"SAL", "DSP", "WHS", "FIN", "MGR", "ADM"}),
        schema={"type": "object", "properties": {}, "additionalProperties": False},
    ),
    "scan_fleet_turnaround_dsp": ToolSpec(
        name="scan_fleet_turnaround_dsp",
        description="Scan vehicle bookings and trips for tight turnaround risks < 60 min (DSP).",
        read_only=True,
        allowed_roles=frozenset({"SAL", "DSP", "WHS", "FIN", "MGR", "ADM"}),
        schema={"type": "object", "properties": {}, "additionalProperties": False},
    ),
    "scan_warehouse_ledger_whs": ToolSpec(
        name="scan_warehouse_ledger_whs",
        description="Scan warehouse lots and documents for backdated entries and ledger integrity I-1 (WHS).",
        read_only=True,
        allowed_roles=frozenset({"SAL", "DSP", "WHS", "FIN", "MGR", "ADM"}),
        schema={"type": "object", "properties": {}, "additionalProperties": False},
    ),
    "scan_incomplete_requests_sal": ToolSpec(
        name="scan_incomplete_requests_sal",
        description="Scan service requests for missing mandatory intake fields (D-17 / SAL).",
        read_only=True,
        allowed_roles=frozenset({"SAL", "DSP", "WHS", "FIN", "MGR", "ADM"}),
        schema={"type": "object", "properties": {}, "additionalProperties": False},
    ),
    "check_ai_queue_and_health": ToolSpec(
        name="check_ai_queue_and_health",
        description="Check pending A1 approval queue and AI runtime health anomalies (MGR/ADM).",
        read_only=True,
        allowed_roles=frozenset({"SAL", "DSP", "WHS", "FIN", "MGR", "ADM"}),
        schema={"type": "object", "properties": {}, "additionalProperties": False},
    ),
    "persist_idempotent_snapshot": ToolSpec(
        name="persist_idempotent_snapshot",
        description="Persist idempotent EOD reconciliation snapshot and preserve CLOSED issue states.",
        read_only=True,
        allowed_roles=frozenset({"SAL", "DSP", "WHS", "FIN", "MGR", "ADM"}),
        schema={"type": "object", "properties": {}, "additionalProperties": False},
    ),
}
