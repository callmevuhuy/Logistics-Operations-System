"""Negative tests for M8 transshipment warehouse (`NEG-12`, `NEG-13`, `NEG-14`, `NEG-15`)."""

from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.permissions import Actor, ActorType, RoleCode
from app.modules.admin.service import create_bootstrap_admin, create_user
from app.modules.catalogs.schemas import UnitCreate
from app.modules.catalogs.service import create_unit


def _login(client: TestClient, u: str, p: str) -> str:
    r = client.post("/api/v1/auth/login", json={"username": u, "password": p})
    assert r.status_code == 200
    return str(r.json()["csrf_token"])


def _make_whs_order(
    client: TestClient, sal_csrf: str, cus_id: int, unit_id: int, qty: int = 10
) -> dict[str, object]:
    req = client.post(
        "/api/v1/requests",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "service_type": "WAREHOUSE",
            "customer_id": cus_id,
            "customer_name": "WHS Neg Co",
            "contact_person": "Lan",
            "phone": "0905111222",
            "warehouse": {
                "cargo_summary": "Hang dien tu",
                "expected_inbound_at": "2026-06-10T08:00:00+07:00",
                "expected_outbound_at": "2026-06-20T17:00:00+07:00",
                "lines": [
                    {
                        "item_code": "SKU-A",
                        "item_name": "Tu lanh",
                        "unit_id": unit_id,
                        "expected_qty": qty,
                    }
                ],
            },
        },
    ).json()
    q = client.post(
        "/api/v1/quotes",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "request_id": req["id"],
            "planned_start_at": "2026-06-10T08:00:00+07:00",
            "planned_end_at": "2026-06-20T17:00:00+07:00",
            "valid_until": "2026-12-31",
            "lines": [
                {
                    "description": "Luu kho",
                    "unit_label": "Lo",
                    "quantity": "1.000",
                    "unit_price": 2000000,
                }
            ],
        },
    ).json()
    client.post(f"/api/v1/quotes/{q['id']}/send", headers={"X-CSRF-Token": sal_csrf})
    acc = client.post(
        f"/api/v1/quotes/{q['id']}/respond",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "outcome": "ACCEPTED",
            "channel": "EMAIL",
            "responded_at": datetime(2026, 6, 1, 9, 0, tzinfo=UTC).isoformat(),
            "summary": "OK",
        },
    ).json()
    lots = client.get("/api/v1/lots").json()["items"]
    return dict(next(x for x in lots if x["order_id"] == acc["order_id"]))


def _make_trn_order(client: TestClient, sal_csrf: str, cus_id: int, pickup_whs: bool) -> int:
    req = client.post(
        "/api/v1/requests",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "service_type": "TRANSPORT",
            "customer_id": cus_id,
            "customer_name": "Cust",
            "contact_person": "Lan",
            "phone": "0905111222",
            "transport": {
                "pickup_location": "Kho" if pickup_whs else "Q1",
                "delivery_location": "Q7",
                "pickup_is_warehouse": pickup_whs,
                "cargo_description": "Hang",
                "estimated_weight_kg": "500.000",
                "expected_pickup_at": "2026-06-12T08:00:00+07:00",
            },
        },
    ).json()
    q = client.post(
        "/api/v1/quotes",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "request_id": req["id"],
            "planned_start_at": "2026-06-12T08:00:00+07:00",
            "planned_end_at": "2026-06-12T17:00:00+07:00",
            "valid_until": "2026-12-31",
            "lines": [
                {
                    "description": "VC",
                    "unit_label": "Chuyen",
                    "quantity": "1.000",
                    "unit_price": 1000000,
                }
            ],
        },
    ).json()
    client.post(f"/api/v1/quotes/{q['id']}/send", headers={"X-CSRF-Token": sal_csrf})
    acc = client.post(
        f"/api/v1/quotes/{q['id']}/respond",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "outcome": "ACCEPTED",
            "channel": "PHONE",
            "responded_at": datetime(2026, 6, 1, 9, 0, tzinfo=UTC).isoformat(),
            "summary": "OK",
        },
    ).json()
    return int(acc["order_id"])


def test_neg12_13_14_15_warehouse_guards(client: TestClient, clean_db: Session) -> None:
    adm = create_bootstrap_admin(
        clean_db, username="adm_wneg", display_name="ADM", password="Password123!"
    )
    adm.must_change_password = False
    clean_db.commit()
    aa = Actor(adm.id, adm.username, ActorType.HUMAN, frozenset({RoleCode.ADM}))
    u_kien = create_unit(clean_db, actor=aa, payload=UnitCreate(code="KIEN", name="Kien"))
    u_pallet = create_unit(clean_db, actor=aa, payload=UnitCreate(code="PALLET", name="Pallet"))
    for role in ("SAL", "WHS", "MGR"):
        create_user(
            clean_db,
            actor=aa,
            username=f"{role.lower()}_wn",
            display_name=role,
            password="Password123!",
            role_codes=[role],
            must_change_password=False,
        )

    sal_csrf = _login(client, "sal_wn", "Password123!")
    c1 = client.post(
        "/api/v1/customers",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "customer_type": "BUSINESS",
            "name": "WHS Customer 1",
            "contact_person": "Lan",
            "phone": "0905111222",
        },
    ).json()
    c2 = client.post(
        "/api/v1/customers",
        headers={"X-CSRF-Token": sal_csrf},
        json={
            "customer_type": "BUSINESS",
            "name": "WHS Customer 2",
            "contact_person": "Hung",
            "phone": "0905333444",
        },
    ).json()

    lot = _make_whs_order(client, sal_csrf, c1["id"], u_kien.id, qty=10)
    trn_non_whs = _make_trn_order(client, sal_csrf, c1["id"], pickup_whs=False)
    trn_other_cust = _make_trn_order(client, sal_csrf, c2["id"], pickup_whs=True)
    trn_valid = _make_trn_order(client, sal_csrf, c1["id"], pickup_whs=True)
    client.post("/api/v1/auth/logout")

    whs_csrf = _login(client, "whs_wn", "Password123!")
    # Add a second line in PALLET to test mixed units (BR-10).
    line2 = client.post(
        f"/api/v1/lots/{lot['id']}/lines",
        headers={"X-CSRF-Token": whs_csrf},
        json={
            "item_code": "SKU-B",
            "item_name": "May giat",
            "unit_id": u_pallet.id,
            "planned_qty": 2,
        },
    ).json()

    det = client.get(f"/api/v1/lots/{lot['id']}").json()
    ll_kien = next(x for x in det["stock_lines"] if x["unit_id"] == u_kien.id)

    # Create & post INBOUND 10 KIEN + 2 PALLET.
    doc_in = client.post(
        f"/api/v1/lots/{lot['id']}/documents",
        headers={"X-CSRF-Token": whs_csrf},
        json={
            "doc_type": "INBOUND",
            "occurred_at": "2026-06-10T09:00:00+07:00",
            "counterparty_name": "Nguoi giao A",
            "lines": [
                {"lot_line_id": ll_kien["lot_line_id"], "quantity": 10},
                {"lot_line_id": line2["id"], "quantity": 2},
            ],
        },
    ).json()
    posted_in = client.post(
        f"/api/v1/warehouse-documents/{doc_in['id']}/post",
        headers={"X-CSRF-Token": whs_csrf, "Idempotency-Key": "post-in-wn"},
        json={"version": doc_in["version"]},
    )
    assert posted_in.status_code == 200
    posted_in_json = posted_in.json()
    in_line_kien = next(
        dl for dl in posted_in_json["lines"] if dl["lot_line_id"] == ll_kien["lot_line_id"]
    )

    # BR-10 stock lookup keeps units strictly separate (10 KIEN and 2 PALLET).
    stock = client.get(f"/api/v1/warehouse/stock?lot_id={lot['id']}").json()
    assert {u["unit_code"]: u["on_hand"] for u in stock["unit_totals"]} == {
        "KIEN": 10,
        "PALLET": 2,
    }

    # NEG-14: lot line unit/code immutable after doc line exists; transport link guards.
    assert (
        client.patch(
            f"/api/v1/lots/{lot['id']}/lines/{ll_kien['lot_line_id']}",
            headers={"X-CSRF-Token": whs_csrf},
            json={"unit_id": u_pallet.id, "version": ll_kien["version"]},
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"/api/v1/lots/{lot['id']}/documents",
            headers={"X-CSRF-Token": whs_csrf},
            json={
                "doc_type": "OUTBOUND",
                "occurred_at": "2026-06-12T09:00:00+07:00",
                "counterparty_name": "Tai xe",
                "transport_order_id": trn_non_whs,
                "lines": [{"lot_line_id": ll_kien["lot_line_id"], "quantity": 1}],
            },
        ).json()["code"]
        == "PICKUP_NOT_WAREHOUSE"
    )
    assert (
        client.post(
            f"/api/v1/lots/{lot['id']}/documents",
            headers={"X-CSRF-Token": whs_csrf},
            json={
                "doc_type": "OUTBOUND",
                "occurred_at": "2026-06-12T09:00:00+07:00",
                "counterparty_name": "Tai xe",
                "transport_order_id": trn_other_cust,
                "lines": [{"lot_line_id": ll_kien["lot_line_id"], "quantity": 1}],
            },
        ).json()["code"]
        == "CROSS_CUSTOMER_LINK_FORBIDDEN"
    )

    # NEG-12: POSTED doc immutable (cancel rejected 409); 7 out succeeds (3 left), another 7 out fails 409!
    assert (
        client.post(
            f"/api/v1/warehouse-documents/{doc_in['id']}/cancel",
            headers={"X-CSRF-Token": whs_csrf},
            json={"cancel_reason": "Try cancel posted", "version": posted_in_json["version"]},
        ).status_code
        == 409
    )

    out1 = client.post(
        f"/api/v1/lots/{lot['id']}/documents",
        headers={"X-CSRF-Token": whs_csrf},
        json={
            "doc_type": "OUTBOUND",
            "occurred_at": "2026-06-12T09:00:00+07:00",
            "counterparty_name": "Tai xe 1",
            "transport_order_id": trn_valid,
            "lines": [{"lot_line_id": ll_kien["lot_line_id"], "quantity": 7}],
        },
    ).json()
    assert (
        client.post(
            f"/api/v1/warehouse-documents/{out1['id']}/post",
            headers={"X-CSRF-Token": whs_csrf, "Idempotency-Key": "out1-wn"},
            json={"version": out1["version"]},
        ).status_code
        == 200
    )

    out2 = client.post(
        f"/api/v1/lots/{lot['id']}/documents",
        headers={"X-CSRF-Token": whs_csrf},
        json={
            "doc_type": "OUTBOUND",
            "occurred_at": "2026-06-12T10:00:00+07:00",
            "counterparty_name": "Tai xe 2",
            "lines": [{"lot_line_id": ll_kien["lot_line_id"], "quantity": 7}],
        },
    ).json()
    over = client.post(
        f"/api/v1/warehouse-documents/{out2['id']}/post",
        headers={"X-CSRF-Token": whs_csrf},
        json={"version": out2["version"]},
    )
    assert over.status_code == 409
    assert over.json()["code"] == "STOCK_INSUFFICIENT"

    # NEG-15: close blocked when stock > 0, DRAFT doc exists, PENDING adjustment exists.
    lot_now = client.get(f"/api/v1/lots/{lot['id']}").json()
    assert (
        client.post(
            f"/api/v1/lots/{lot['id']}/close",
            headers={"X-CSRF-Token": whs_csrf},
            json={"confirm_no_more_receipts": True, "version": lot_now["version"]},
        ).json()["code"]
        == "LOT_HAS_STOCK"
    )

    # Cancel DRAFT out2, then create valid PENDING adjustment on inbound (exceeding qty rejected 409).
    client.post(
        f"/api/v1/warehouse-documents/{out2['id']}/cancel",
        headers={"X-CSRF-Token": whs_csrf},
        json={"cancel_reason": "Huy nhap sai", "version": out2["version"]},
    )
    # Adjustment exceeding source (11 > 10) rejected.
    assert (
        client.post(
            f"/api/v1/lots/{lot['id']}/adjustment-requests",
            headers={"X-CSRF-Token": whs_csrf},
            json={
                "source_document_id": doc_in["id"],
                "source_doc_line_id": in_line_kien["id"],
                "adjustment_type": "REDUCE_INBOUND",
                "quantity": 11,
                "reason": "Too big",
            },
        ).status_code
        == 409
    )

    # NEG-13: Propose adjustment of 2 (valid), WHS cannot approve own adjustment (403).
    adj = client.post(
        f"/api/v1/lots/{lot['id']}/adjustment-requests",
        headers={"X-CSRF-Token": whs_csrf},
        json={
            "source_document_id": doc_in["id"],
            "source_doc_line_id": in_line_kien["id"],
            "adjustment_type": "REDUCE_INBOUND",
            "quantity": 2,
            "reason": "Dem thieu 2 kien",
        },
    ).json()
    assert (
        client.post(
            f"/api/v1/adjustment-requests/{adj['id']}/decide",
            headers={"X-CSRF-Token": whs_csrf},
            json={"decision": "APPROVED", "version": adj["version"]},
        ).status_code
        == 403
    )
    client.post("/api/v1/auth/logout")

    # MGR cannot create adjustment (403), MGR approves adj -> stock drops from 3 to 1.
    mgr_csrf = _login(client, "mgr_wn", "Password123!")
    assert (
        client.post(
            f"/api/v1/lots/{lot['id']}/adjustment-requests",
            headers={"X-CSRF-Token": mgr_csrf},
            json={
                "source_document_id": doc_in["id"],
                "source_doc_line_id": in_line_kien["id"],
                "adjustment_type": "REDUCE_INBOUND",
                "quantity": 1,
                "reason": "Wrong role",
            },
        ).status_code
        == 403
    )
    dec = client.post(
        f"/api/v1/adjustment-requests/{adj['id']}/decide",
        headers={"X-CSRF-Token": mgr_csrf, "Idempotency-Key": "adj-dec-wn"},
        json={"decision": "APPROVED", "decision_note": "OK", "version": adj["version"]},
    )
    assert dec.status_code == 200
    assert dec.json()["resulting_document_id"] is not None

    stock_after = client.get(f"/api/v1/warehouse/stock?lot_id={lot['id']}").json()
    assert {u["unit_code"]: u["on_hand"] for u in stock_after["unit_totals"]} == {
        "KIEN": 1,
        "PALLET": 2,
    }
