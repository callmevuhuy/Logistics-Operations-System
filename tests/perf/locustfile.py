"""Locust load script per NFR-04 / docs/05_TEST_PLAN.md §2 (50 internal + 200 public)."""

from locust import HttpUser, between, task


class PublicVisitor(HttpUser):
    wait_time = between(1, 3)

    @task(5)
    def view_landing(self) -> None:
        self.client.get("/")

    @task(2)
    def view_services(self) -> None:
        self.client.get("/pages/transport")


class InternalStaff(HttpUser):
    wait_time = between(1, 2)

    def on_start(self) -> None:
        res = self.client.post(
            "/api/v1/auth/login", json={"username": "uat_mgr", "password": "UatPass@2026!"}
        )
        if res.status_code == 200:
            self.client.headers.update({"X-CSRF-Token": res.json()["csrf_token"]})

    @task(4)
    def dashboard_summary(self) -> None:
        self.client.get("/api/v1/dashboard")

    @task(3)
    def list_orders(self) -> None:
        self.client.get("/api/v1/orders?page=1&page_size=20")

    @task(2)
    def warehouse_stock(self) -> None:
        self.client.get("/api/v1/warehouse/stock")
