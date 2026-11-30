"""NEG-23: CMS draft/hidden isolation, nh3 XSS sanitization, last service/contact guards."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.modules.admin.service import create_bootstrap_admin


def test_neg23_cms_xss_sanitization_hidden_404_and_last_guards(
    client: TestClient, clean_db: Session
) -> None:
    adm = create_bootstrap_admin(
        clean_db, username="adm_cms", display_name="ADM CMS", password="Password123!"
    )
    adm.must_change_password = False
    clean_db.commit()

    login = client.post(
        "/api/v1/auth/login", json={"username": "adm_cms", "password": "Password123!"}
    )
    csrf = str(login.json()["csrf_token"])

    # XSS script tag is stripped via nh3 on save.
    p_trn = client.post(
        "/api/v1/admin/cms/pages",
        headers={"X-CSRF-Token": csrf},
        json={
            "slug": "dich-vu-van-tai",
            "page_type": "SERVICE_TRANSPORT",
            "service_type": "TRANSPORT",
            "title": "Vận tải nội địa",
            "body_html": "<p>An toàn</p><script>alert('xss')</script>",
            "status": "PUBLISHED",
        },
    )
    assert p_trn.status_code == 201
    assert "<script>" not in p_trn.json()["body_html"]
    assert "<p>An toàn</p>" in p_trn.json()["body_html"]

    # Create a DRAFT FAQ page -> public sees 404, ADM preview sees 200.
    p_faq = client.post(
        "/api/v1/admin/cms/pages",
        headers={"X-CSRF-Token": csrf},
        json={
            "slug": "faq-nhap",
            "page_type": "FAQ",
            "title": "Câu hỏi nháp",
            "body_html": "<p>Nội dung nháp</p>",
            "status": "DRAFT",
        },
    )
    assert p_faq.status_code == 201
    assert client.get("/api/v1/public/pages/faq-nhap").status_code == 404
    assert client.get("/pages/faq-nhap").status_code == 404
    assert client.get(f"/api/v1/admin/cms/pages/{p_faq.json()['id']}/preview").status_code == 200

    # Published page renders on public web without script tags.
    pub_page = client.get("/pages/dich-vu-van-tai")
    assert pub_page.status_code == 200
    assert "Vận tải nội địa" in pub_page.text
    assert "<script>" not in pub_page.text

    # Cannot hide the last PUBLISHED service page for an active service (trigger #23).
    hide_last = client.patch(
        f"/api/v1/admin/cms/pages/{p_trn.json()['id']}",
        headers={"X-CSRF-Token": csrf},
        json={"status": "HIDDEN", "version": p_trn.json()["version"]},
    )
    assert hide_last.status_code == 422

    # Create active PHONE contact and verify last active contact is protected when CMS published.
    c1 = client.post(
        "/api/v1/catalogs/contacts",
        headers={"X-CSRF-Token": csrf},
        json={"contact_type": "PHONE", "label": "Hotline", "value": "19001000", "is_primary": True},
    )
    assert c1.status_code == 201
    deact_last = client.patch(
        f"/api/v1/catalogs/contacts/{c1.json()['id']}",
        headers={"X-CSRF-Token": csrf},
        json={"status": "INACTIVE", "version": c1.json()["version"]},
    )
    assert deact_last.status_code == 422

    # Public home renders cleanly at mobile/desktop (PUB-01).
    home = client.get("/")
    assert home.status_code == 200
    assert "Hotline" in home.text
