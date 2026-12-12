"""Settings → Policies: built-in pages with shipped defaults, plus admin-added pages."""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from app.documents import AdminAccount, PolicyPage, Role
from app.main import create_app
from app.security import create_access_token
from app.services import policy_pages as svc


def test_every_built_in_page_ships_a_default():
    for slug in svc.BUILT_IN:
        body = svc.default_body(slug)
        assert "<h2>" in body and "<script" not in body


def test_slugify():
    assert svc.slugify("  Cancellation & Exchange Policy! ") == "cancellation-exchange-policy"
    assert svc.slugify("---") == ""


@pytest.fixture
async def admin_client(db):
    role = Role(name="Owner", permissions=["*"])
    await role.insert()
    admin = AdminAccount(email="owner@example.com", name="Owner", roleId=str(role.id))
    await admin.insert()
    transport = ASGITransport(app=create_app(with_lifespan=False))
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client, f"Bearer {create_access_token(admin.id)}"


async def test_admin_routes_need_an_admin(admin_client):
    client, _ = admin_client
    assert (await client.get("/api/admin/policies")).status_code == 401
    assert (await client.post("/api/admin/policies", json={"title": "X", "body": "<p>x</p>"})).status_code == 401
    assert (await client.put("/api/admin/policies/privacy-policy", json={"title": "X"})).status_code == 401


async def test_built_in_pages_serve_defaults_until_edited_then_reset(admin_client):
    client, token = admin_client

    links = (await client.get("/api/policies")).json()["pages"]
    assert [p["path"] for p in links] == ["/privacy-policy", "/terms-and-conditions", "/return-refund"]
    page = (await client.get("/api/policies/privacy-policy")).json()
    assert page["title"] == "Privacy Policy" and page["customized"] is False
    assert "Grievance Officer" in page["body"]

    client.headers["Authorization"] = token
    saved = await client.put(
        "/api/admin/policies/privacy-policy",
        json={"title": "Privacy", "body": '<h2>New</h2><p onclick="x()">Hi<script>alert(1)</script></p>'},
    )
    assert saved.status_code == 200
    assert saved.json()["customized"] is True
    public = (await client.get("/api/policies/privacy-policy")).json()
    assert public["title"] == "Privacy"
    assert public["body"] == "<h2>New</h2><p>Hi</p>"
    assert public["metaDescription"].startswith("Urban Aana privacy policy")

    reset = await client.delete("/api/admin/policies/privacy-policy")
    assert reset.json()["reset"] is True
    assert (await client.get("/api/policies/privacy-policy")).json()["customized"] is False


async def test_built_in_pages_stay_published_and_keep_their_url(admin_client):
    client, token = admin_client
    client.headers["Authorization"] = token
    unpublish = await client.put("/api/admin/policies/return-refund", json={"published": False})
    assert unpublish.status_code == 400
    rename = await client.put("/api/admin/policies/return-refund", json={"slug": "returns"})
    assert rename.status_code == 400
    hide = await client.put("/api/admin/policies/return-refund", json={"showInFooter": False})
    assert hide.status_code == 200 and hide.json()["showInFooter"] is False


async def test_admin_adds_edits_and_deletes_a_page(admin_client):
    client, token = admin_client
    client.headers["Authorization"] = token

    created = await client.post(
        "/api/admin/policies",
        json={"title": "Cancellation Policy", "body": "Cancel within 24 hours.\n\nNo fees.", "showInFooter": True},
    )
    assert created.status_code == 201
    page = created.json()
    assert page["slug"] == "cancellation-policy" and page["path"] == "/policies/cancellation-policy"
    assert page["body"] == "<p>Cancel within 24 hours.</p><p>No fees.</p>"

    tidy = await client.put(
        "/api/admin/policies/cancellation-policy", json={"body": "<h2>Cancel</h2><p>Within a day.</p><p></p><p><br></p>"}
    )
    assert tidy.json()["body"] == "<h2>Cancel</h2><p>Within a day.</p>"
    assert page["position"] > max(p["position"] for p in svc.BUILT_IN.values())

    dupe = await client.post("/api/admin/policies", json={"title": "Cancellation policy", "body": "<p>x</p>"})
    assert dupe.status_code == 409
    clash = await client.post("/api/admin/policies", json={"title": "x", "slug": "privacy-policy", "body": "<p>x</p>"})
    assert clash.status_code == 409
    reserved = await client.post("/api/admin/policies", json={"title": "x", "slug": "new", "body": "<p>x</p>"})
    assert reserved.status_code == 400
    empty = await client.post("/api/admin/policies", json={"title": "Empty", "body": "  "})
    assert empty.status_code == 400

    moved = await client.put(
        "/api/admin/policies/cancellation-policy", json={"slug": "cancellations", "published": False}
    )
    assert moved.status_code == 200 and moved.json()["path"] == "/policies/cancellations"
    # Drafts stay out of the storefront but remain in admin.
    assert (await client.get("/api/policies/cancellations")).status_code == 404
    assert "cancellations" not in [p["slug"] for p in (await client.get("/api/policies")).json()["pages"]]
    admin_list = (await client.get("/api/admin/policies")).json()["pages"]
    assert [p["slug"] for p in admin_list][-1] == "cancellations"

    assert (await client.delete("/api/admin/policies/cancellations")).json()["deleted"] is True
    assert await PolicyPage.find_one(PolicyPage.slug == "cancellations") is None
    assert (await client.delete("/api/admin/policies/cancellations")).status_code == 404


async def test_unknown_public_page_is_404(admin_client):
    client, _ = admin_client
    assert (await client.get("/api/policies/nope")).status_code == 404
