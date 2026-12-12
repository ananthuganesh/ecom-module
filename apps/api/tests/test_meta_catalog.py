from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timedelta
from urllib.parse import parse_qs

import httpx
import pytest

from app.config import get_settings
from app.documents import MetaCatalogItem, Order, OrderItem, Pricing, Product
from app.main import create_app
from app.services import conversions, meta_catalog

SITE = "https://shop.test"
# Building a Product needs Beanie initialised, so every test gets the mock DB.
pytestmark = pytest.mark.usefixtures("db")


@pytest.fixture(autouse=True)
def site(monkeypatch):
    monkeypatch.setenv("PUBLIC_WEB_URL", SITE)


@pytest.fixture
def configured(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "meta_catalog_id", "cat1", raising=False)
    monkeypatch.setattr(s, "meta_catalog_access_token", "tok", raising=False)
    monkeypatch.setattr(s, "meta_graph_version", "v23.0", raising=False)
    yield s


@pytest.fixture
def graph(monkeypatch):
    """Capture items_batch calls; set state["fail"] or state["reject"] to change the answer."""
    state: dict = {"calls": [], "fail": False, "reject": {}}

    def handler(request: httpx.Request) -> httpx.Response:
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        reqs = json.loads(form["requests"])
        state["calls"].append({"url": str(request.url), "form": form, "requests": reqs})
        if state["fail"]:
            return httpx.Response(500, json={"error": {"message": "Service temporarily unavailable"}})
        validation = [
            {"retailer_id": rid, "errors": [{"message": msg}]} for rid, msg in state["reject"].items()
        ]
        return httpx.Response(200, json={"handles": ["h1"], "validation_status": validation})

    original = httpx.AsyncClient.__init__

    def patched(self, *args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        original(self, *args, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "__init__", patched)
    return state


def _product(**overrides) -> Product:
    data = dict(
        productId="GSRGDMXGKR",
        productName="Luffy Tee",
        slug="luffy-tee",
        description="<p>Bold <strong>print</strong></p>",
        category="T-Shirt",
        brand="Urban Aana",
        pricing=Pricing(mrp=1499, sellingPrice=999),
        thumbnails=["https://img.test/a.webp", "/uploads/b.webp"],
        totalStock=5,
        colors=["Black"],
        gender="Men",
    )
    data.update(overrides)
    return Product(**data)


# --------------------------------------------------------------------------
# Item mapping
# --------------------------------------------------------------------------


async def test_item_matches_product_page():
    item = meta_catalog.product_item(_product(), SITE)
    assert item["id"] == "GSRGDMXGKR"
    assert item["title"] == "Luffy Tee"
    assert item["description"] == "Bold print"
    assert item["price"] == "1499.00 INR"  # MRP, struck through
    assert item["sale_price"] == "999.00 INR"  # what the page charges
    assert item["availability"] == "in stock"
    assert item["link"] == f"{SITE}/product/luffy-tee"
    assert item["image_link"] == "https://img.test/a.webp"
    assert item["additional_image_link"] == f"{SITE}/uploads/b.webp"
    assert item["product_type"] == "T-Shirt"
    assert item["gender"] == "male"


async def test_item_without_discount_has_no_sale_price():
    item = meta_catalog.product_item(_product(pricing=Pricing(mrp=999, sellingPrice=999)), SITE)
    assert item["price"] == "999.00 INR"
    assert "sale_price" not in item


async def test_offer_price_wins_like_the_product_page():
    item = meta_catalog.product_item(
        _product(pricing=Pricing(mrp=1499, sellingPrice=999, offerPrice=899)), SITE
    )
    assert item["sale_price"] == "899.00 INR"


async def test_sold_out_product_is_out_of_stock():
    assert meta_catalog.product_item(_product(totalStock=0), SITE)["availability"] == "out of stock"


@pytest.mark.parametrize(
    "overrides",
    [{"status": "draft"}, {"pricing": Pricing()}, {"thumbnails": []}, {"productName": ""}],
)
async def test_unlistable_products_are_left_out(overrides):
    assert meta_catalog.product_item(_product(**overrides), SITE) is None


async def test_id_falls_back_to_mongo_id_without_a_code():
    product = _product(productId=None)
    await product.insert()
    assert meta_catalog.product_item(product, SITE)["id"] == str(product.id)


# --------------------------------------------------------------------------
# Feed
# --------------------------------------------------------------------------


async def test_feed_endpoint_lists_live_products():
    await _product().insert()
    await _product(productId="DRAFT1", status="draft").insert()
    transport = httpx.ASGITransport(app=create_app(with_lifespan=False))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/api/feeds/meta-catalog.csv")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(resp.text)))
    assert [r["id"] for r in rows] == ["GSRGDMXGKR"]
    assert rows[0]["sale_price"] == "999.00 INR"


# --------------------------------------------------------------------------
# Push
# --------------------------------------------------------------------------


async def test_sync_is_off_without_a_catalog(graph):
    await _product().insert()
    assert await meta_catalog.sync_once() == {"skipped": "not configured"}
    assert graph["calls"] == []


@pytest.mark.usefixtures("configured")
async def test_full_sync_pushes_then_skips_unchanged(graph):
    await _product().insert()
    result = await meta_catalog.sync_once()
    assert result["sent"] == 1
    call = graph["calls"][0]
    assert call["url"].endswith("/v23.0/cat1/items_batch")
    assert call["form"]["item_type"] == "PRODUCT_ITEM"
    assert call["requests"][0]["method"] == "UPDATE"
    assert call["requests"][0]["data"]["id"] == "GSRGDMXGKR"
    row = await MetaCatalogItem.find_one({"retailerId": "GSRGDMXGKR"})
    assert row.live and not row.dirty

    await meta_catalog.sync_once()
    assert len(graph["calls"]) == 1  # nothing changed, nothing sent


@pytest.mark.usefixtures("configured")
async def test_sell_out_is_pushed_on_the_next_tick(graph):
    product = _product()
    await product.insert()
    await meta_catalog.sync_once()
    tick = datetime.utcnow()

    product.totalStock = 0
    product.updatedAt = datetime.utcnow()
    await product.save()
    await meta_catalog.sync_once(since=tick - timedelta(seconds=1))
    pushed = graph["calls"][-1]["requests"][0]
    assert pushed["data"]["availability"] == "out of stock"


@pytest.mark.usefixtures("configured")
async def test_incremental_tick_ignores_untouched_products(graph):
    await _product().insert()
    await meta_catalog.sync_once()
    await meta_catalog.sync_once(since=datetime.utcnow() + timedelta(seconds=1))
    assert len(graph["calls"]) == 1


@pytest.mark.usefixtures("configured")
async def test_deleted_product_is_removed(graph):
    product = _product()
    await product.insert()
    await meta_catalog.sync_once()

    await product.delete()
    await meta_catalog.mark_dirty(str(product.id))
    await meta_catalog.sync_once(since=datetime.utcnow() + timedelta(seconds=1))
    assert graph["calls"][-1]["requests"] == [{"method": "DELETE", "data": {"id": "GSRGDMXGKR"}}]
    row = await MetaCatalogItem.find_one({"retailerId": "GSRGDMXGKR"})
    assert not row.live and not row.dirty


@pytest.mark.usefixtures("configured")
async def test_drafted_product_is_removed_by_full_sync(graph):
    product = _product()
    await product.insert()
    await meta_catalog.sync_once()
    product.status = "draft"
    await product.save()
    result = await meta_catalog.sync_once()
    assert result["deletes"] == 1


@pytest.mark.usefixtures("configured")
async def test_changed_code_replaces_the_old_item(graph):
    product = _product()
    await product.insert()
    await meta_catalog.sync_once()
    product.productId = "NEWCODE"
    await product.save()
    await meta_catalog.sync_once()
    methods = {(r["method"], r["data"]["id"]) for r in graph["calls"][-1]["requests"]}
    assert methods == {("UPDATE", "NEWCODE"), ("DELETE", "GSRGDMXGKR")}


@pytest.mark.usefixtures("configured")
async def test_failed_call_is_retried_next_tick(graph):
    await _product().insert()
    graph["fail"] = True
    result = await meta_catalog.sync_once()
    assert result["failed"] == 1
    row = await MetaCatalogItem.find_one({"retailerId": "GSRGDMXGKR"})
    assert row.dirty and "unavailable" in row.error

    graph["fail"] = False
    await meta_catalog.sync_once(since=datetime.utcnow() + timedelta(seconds=1))
    row = await MetaCatalogItem.find_one({"retailerId": "GSRGDMXGKR"})
    assert row.live and not row.dirty and row.error is None


@pytest.mark.usefixtures("configured")
async def test_rejected_item_records_the_reason_without_looping(graph):
    await _product().insert()
    graph["reject"] = {"GSRGDMXGKR": "Invalid image"}
    result = await meta_catalog.sync_once()
    assert result["rejected"] == 1
    row = await MetaCatalogItem.find_one({"retailerId": "GSRGDMXGKR"})
    assert row.error == "Invalid image" and not row.live

    await meta_catalog.sync_once()
    assert len(graph["calls"]) == 1  # unchanged: not resent until it's fixed
    status = await meta_catalog.status()
    assert status["errors"][0]["error"] == "Invalid image"


# --------------------------------------------------------------------------
# Conversions API uses the catalog id
# --------------------------------------------------------------------------


async def test_purchase_content_ids_match_the_catalog():
    product = _product()
    await product.insert()
    order = Order(
        items=[OrderItem(productId=str(product.id), productName="Luffy Tee", quantity=1, price=999)],
        finalPrice=999,
    )
    items = await conversions._items(order)
    assert items[0]["item_id"] == "GSRGDMXGKR"
