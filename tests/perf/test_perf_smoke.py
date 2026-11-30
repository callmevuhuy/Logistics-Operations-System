"""Automated NFR-04 latency smoke check (read p95 <= 2s, write p95 <= 3s) on real PostgreSQL."""

import time

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from scripts.seed_perf import seed_perf_dataset
from scripts.seed_uat import seed_uat_data


def _p95(samples: list[float]) -> float:
    ordered = sorted(samples)
    idx = max(0, int(0.95 * (len(ordered) - 1)))
    return ordered[idx]


def test_nfr04_read_write_latency_smoke(client: TestClient, clean_db: Session) -> None:
    """Seed UAT + scaled perf batch and verify p95 latencies satisfy NFR-04 thresholds."""
    seed_uat_data(clean_db)
    seed_perf_dataset(clean_db, orders_count=200, stock_txns_count=1000, vehicles_count=30)

    res = client.post(
        "/api/v1/auth/login", json={"username": "uat_mgr", "password": "UatPass@2026!"}
    )
    assert res.status_code == 200

    read_latencies: list[float] = []
    for path in (
        "/",
        "/api/v1/dashboard",
        "/api/v1/orders?page=1&page_size=20",
        "/api/v1/warehouse/stock",
        "/api/v1/trips?page=1&page_size=20",
        "/api/v1/rentals?page=1&page_size=20",
    ):
        for _ in range(3):
            t0 = time.perf_counter()
            r = client.get(path)
            assert r.status_code == 200
            read_latencies.append(time.perf_counter() - t0)

    client.post("/api/v1/auth/logout")
    sal_csrf = client.post(
        "/api/v1/auth/login", json={"username": "uat_sal", "password": "UatPass@2026!"}
    ).json()["csrf_token"]

    write_latencies: list[float] = []
    for idx in range(10):
        t0 = time.perf_counter()
        w = client.post(
            "/api/v1/requests",
            headers={"X-CSRF-Token": sal_csrf},
            json={
                "service_type": "TRANSPORT",
                "customer_name": f"Perf Client {idx}",
                "contact_person": "Contact",
                "phone": f"090800{idx:04d}",
            },
        )
        assert w.status_code == 201
        write_latencies.append(time.perf_counter() - t0)

    assert _p95(read_latencies) <= 2.0
    assert _p95(write_latencies) <= 3.0
