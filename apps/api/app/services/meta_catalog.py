"""Keep the Meta (Facebook/Instagram) product catalog in step with the store.

Two paths, both built from ``product_item`` so they can never disagree:

* **Push** (``sync_once`` / ``meta_catalog_sync_loop``): every few seconds, the
  products whose ``updatedAt`` moved are turned into catalog items and only the
  ones whose fields actually changed go to Meta's Catalog Batch API. Every write
  that matters already stamps ``updatedAt`` (stock via ``stock.sync_product_stock``,
  admin edits, the sale sweep), so a sell-out during a sale reaches Meta within
  one tick. ``MetaCatalogItem`` remembers what Meta holds, so unchanged products
  cost nothing and failed pushes are retried.
* **Feed** (``feed_csv``): the whole catalog as a CSV that Meta fetches on a
  schedule. It's the backstop if a push is ever lost, and the only path needed
  when no catalog token is configured.

The item ``id`` is ``catalog_id(product)``: the product code, else the Mongo id.
The Pixel and Conversions API send the same value as ``content_ids``, which is
how Meta matches a shopper's events to the products it shows them.
"""

from __future__ import annotations

import asyncio
import csv
import hashlib
import io
import json
import logging
import re
from datetime import datetime, timedelta
from typing import Any, Iterable

import httpx
from bson import ObjectId

from app.config import get_settings
from app.documents import MetaCatalogItem, Product, Setting

logger = logging.getLogger(__name__)

TICK_SECONDS = 30.0
# A full pass catches anything the incremental ticks missed (hard deletes made
# outside the admin, a clock skew, a crash between push and bookkeeping).
FULL_SYNC_EVERY = timedelta(hours=6)
# Incremental ticks re-read a little before the last one: a product saved while a
# tick ran is seen twice rather than never. Unchanged items are skipped by hash.
WATERMARK_OVERLAP = timedelta(seconds=60)
BATCH_SIZE = 1000  # Meta allows 5000 requests per items_batch call
LAST_SYNC_KEY = "metaCatalog.lastFullSync"

BRAND = "Urban Aana"
GOOGLE_CATEGORY = "Apparel & Accessories > Clothing"
FEED_FIELDS = [
    "id",
    "title",
    "description",
    "availability",
    "condition",
    "price",
    "sale_price",
    "link",
    "image_link",
    "additional_image_link",
    "brand",
    "google_product_category",
    "product_type",
    "color",
    "gender",
]
_GENDERS = {
    "men": "male",
    "man": "male",
    "male": "male",
    "women": "female",
    "woman": "female",
    "female": "female",
    "unisex": "unisex",
}
_TAG = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")


# --------------------------------------------------------------------------
# Product → catalog item
# --------------------------------------------------------------------------


def catalog_id(product: Product) -> str:
    """The id Meta knows this product by. Keep in step with toTrackingItem in apps/web/lib/tracking.js."""
    code = str(product.productId or "").strip()
    return code or str(product.id)


def site_url() -> str:
    from app.services import email_templates as tpl

    root = tpl.site_url().rstrip("/")
    return root if re.match(r"^https?://", root, flags=re.I) else f"https://{root}"


def _plain(value: Any) -> str:
    return _SPACE.sub(" ", _TAG.sub(" ", str(value or ""))).strip()


def _absolute(src: Any, root: str) -> str | None:
    raw = str(src or "").strip()
    if not raw:
        return None
    if re.match(r"^https?://", raw, flags=re.I):
        return raw
    return f"{root}{raw}" if raw.startswith("/") else f"{root}/{raw}"


def _images(product: Product, root: str) -> list[str]:
    raw: list[Any] = list(product.thumbnails or [])
    for variant in product.variants or []:
        raw.extend(variant.images or [])
    out: list[str] = []
    for src in raw:
        url = _absolute(src, root)
        if url and url not in out:
            out.append(url)
    return out


def _unit_price(product: Product) -> float | None:
    """What the product page charges. Mirrors unitPrice in apps/web/lib/productJsonLd.js:
    Meta checks the landing page and rejects items whose price doesn't match."""
    pricing = product.pricing
    candidates = [
        getattr(pricing, "offerPrice", None),
        getattr(pricing, "sellingPrice", None),
        product.price,
        getattr(pricing, "mrp", None),
    ]
    for raw in candidates:
        try:
            value = float(raw)
        except (TypeError, ValueError):
            continue
        if value > 0:
            return round(value, 2)
    return None


def _money(value: float) -> str:
    return f"{value:.2f} INR"


def product_item(product: Product, root: str | None = None) -> dict[str, Any] | None:
    """The catalog item for a product, or None if it shouldn't be advertised."""
    if str(product.status or "").lower() == "draft":
        return None
    title = _plain(product.productName or product.name or product.product)
    price = _unit_price(product)
    root = root or site_url()
    images = _images(product, root)
    if not title or price is None or not images:
        return None

    try:
        mrp = float(getattr(product.pricing, "mrp", None) or 0)
    except (TypeError, ValueError):
        mrp = 0.0
    on_sale = mrp > price
    ref = product.slug or str(product.id)
    description = _plain(product.metaDescription or product.description) or title

    item: dict[str, Any] = {
        "id": catalog_id(product),
        "title": title[:200],
        "description": description[:9999],
        # totalStock is sellable stock (reserved units excluded), across all sizes:
        # the product stays advertised while any size can still be bought.
        "availability": "in stock" if int(product.totalStock or 0) > 0 else "out of stock",
        "condition": "new",
        "price": _money(mrp if on_sale else price),
        "link": f"{root}/product/{ref}",
        "image_link": images[0],
        "brand": _plain(product.brand) or BRAND,
        "google_product_category": GOOGLE_CATEGORY,
    }
    if on_sale:
        item["sale_price"] = _money(price)
    if len(images) > 1:
        item["additional_image_link"] = ",".join(images[1:11])
    category = _plain(product.category)
    if category and not ObjectId.is_valid(category):
        item["product_type"] = category
    if product.colors:
        item["color"] = "/".join(product.colors[:3])
    gender = _GENDERS.get(str(product.gender or "").strip().lower())
    if gender:
        item["gender"] = gender
    return item


def item_hash(item: dict[str, Any]) -> str:
    return hashlib.sha1(json.dumps(item, sort_keys=True).encode()).hexdigest()


# --------------------------------------------------------------------------
# Feed
# --------------------------------------------------------------------------


async def feed_csv() -> str:
    root = site_url()
    products = await Product.find({"status": {"$ne": "draft"}}).to_list()
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=FEED_FIELDS, extrasaction="ignore")
    writer.writeheader()
    seen: set[str] = set()
    for product in products:
        item = product_item(product, root)
        if item and item["id"] not in seen:
            seen.add(item["id"])
            writer.writerow(item)
    return buf.getvalue()


# --------------------------------------------------------------------------
# Push
# --------------------------------------------------------------------------


def _config() -> dict[str, str]:
    s = get_settings()
    return {
        "catalog_id": str(s.meta_catalog_id or "").strip(),
        "token": str(s.meta_catalog_access_token or s.meta_capi_access_token or "").strip(),
        "version": str(s.meta_graph_version or "v23.0").strip() or "v23.0",
    }


def configured(cfg: dict[str, str] | None = None) -> bool:
    cfg = cfg or _config()
    return bool(cfg["catalog_id"] and cfg["token"])


async def _send_batch(requests: list[dict[str, Any]], cfg: dict[str, str]) -> dict[str, Any]:
    """POST one items_batch call. Returns {"ok", "errors": {retailer_id: message}, "error"}."""
    url = f"https://graph.facebook.com/{cfg['version']}/{cfg['catalog_id']}/items_batch"
    form = {
        "access_token": cfg["token"],
        "item_type": "PRODUCT_ITEM",
        "allow_upsert": "true",
        "requests": json.dumps(requests),
    }
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(url, data=form)
        data = resp.json() if resp.content else {}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)[:300], "errors": {}}
    if resp.status_code >= 300 or not isinstance(data, dict) or "error" in data:
        err = (data.get("error") or {}).get("message") if isinstance(data, dict) else None
        return {"ok": False, "error": (err or resp.text)[:300], "errors": {}}
    errors: dict[str, str] = {}
    for status in data.get("validation_status") or []:
        messages = [str(e.get("message") or "") for e in status.get("errors") or []]
        if messages and status.get("retailer_id"):
            errors[str(status["retailer_id"])] = "; ".join(m for m in messages if m)[:500]
    return {"ok": True, "errors": errors, "handles": data.get("handles") or []}


async def mark_dirty(product_id: str) -> None:
    """Flag a product's catalog rows for the next tick, e.g. before a hard delete."""
    await MetaCatalogItem.get_pymongo_collection().update_many(
        {"productId": str(product_id)}, {"$set": {"dirty": True}}
    )


async def _products_by_id(ids: Iterable[str]) -> dict[str, Product]:
    oids = [ObjectId(i) for i in ids if ObjectId.is_valid(i)]
    if not oids:
        return {}
    found = await Product.find({"_id": {"$in": oids}}).to_list()
    return {str(p.id): p for p in found}


async def sync_once(*, since: datetime | None = None) -> dict[str, Any]:
    """Push changed products to Meta. ``since=None`` reconciles the whole catalog."""
    cfg = _config()
    if not configured(cfg):
        return {"skipped": "not configured"}

    if since is None:
        products = await Product.find({}).to_list()
        rows = await MetaCatalogItem.find({}).to_list()
    else:
        products = await Product.find({"updatedAt": {"$gte": since}}).to_list()
        dirty = await MetaCatalogItem.find({"dirty": True}).to_list()
        by_id = {str(p.id): p for p in products}
        missing = {r.productId for r in dirty} - set(by_id)
        products.extend((await _products_by_id(missing)).values())
        pids = {str(p.id) for p in products} | missing
        rows = await MetaCatalogItem.find({"productId": {"$in": list(pids)}}).to_list()

    by_pid = {str(p.id): p for p in products}
    rows_by_pid: dict[str, list[MetaCatalogItem]] = {}
    for row in rows:
        rows_by_pid.setdefault(row.productId, []).append(row)

    root = site_url()
    upserts: dict[str, tuple[str, dict[str, Any], str]] = {}  # rid → (pid, item, hash)
    deletes: dict[str, str] = {}  # rid → pid
    settled: list[MetaCatalogItem] = []  # dirty rows that need no call

    for pid in set(by_pid) | set(rows_by_pid):
        product = by_pid.get(pid)
        item = product_item(product, root) if product else None
        existing = rows_by_pid.get(pid, [])
        wanted = item["id"] if item else None
        if item:
            digest = item_hash(item)
            current = next((r for r in existing if r.retailerId == wanted), None)
            # A rejected item keeps its hash, so it is retried once its fields change.
            if current is None or current.hash != digest or current.dirty:
                if wanted not in upserts:
                    upserts[wanted] = (pid, item, digest)
        for row in existing:
            if row.retailerId == wanted:
                continue
            if row.live:
                deletes[row.retailerId] = pid
            elif row.dirty:
                settled.append(row)

    # A code moved from one product to another: the upsert wins over the delete.
    for rid in list(deletes):
        if rid in upserts:
            deletes.pop(rid)

    requests: list[tuple[str, dict[str, Any]]] = [
        (rid, {"method": "UPDATE", "data": item}) for rid, (_, item, _) in upserts.items()
    ] + [(rid, {"method": "DELETE", "data": {"id": rid}}) for rid in deletes]

    now = datetime.utcnow()
    collection = MetaCatalogItem.get_pymongo_collection()
    sent = failed = rejected = 0
    for start in range(0, len(requests), BATCH_SIZE):
        chunk = requests[start : start + BATCH_SIZE]
        result = await _send_batch([req for _, req in chunk], cfg)
        for rid, req in chunk:
            is_delete = req["method"] == "DELETE"
            pid = deletes[rid] if is_delete else upserts[rid][0]
            if not result["ok"]:
                failed += 1
                await collection.update_one(
                    {"retailerId": rid},
                    {
                        "$set": {"productId": pid, "dirty": True, "error": result["error"], "updatedAt": now},
                        "$setOnInsert": {"live": False},
                    },
                    upsert=True,
                )
                continue
            error = result["errors"].get(rid)
            if error:
                rejected += 1
            else:
                sent += 1
            update: dict[str, Any] = {
                "productId": pid,
                "dirty": False,
                "error": error,
                "syncedAt": now,
                "updatedAt": now,
            }
            if is_delete:
                update.update(live=False, hash=None)
            else:
                update.update(live=error is None, hash=upserts[rid][2])
            await collection.update_one({"retailerId": rid}, {"$set": update}, upsert=True)

    for row in settled:
        await collection.update_one({"_id": row.id}, {"$set": {"dirty": False, "updatedAt": now}})

    if since is None:
        await Setting.get_pymongo_collection().update_one(
            {"key": LAST_SYNC_KEY}, {"$set": {"value": now}}, upsert=True
        )
    return {
        "upserts": len(upserts),
        "deletes": len(deletes),
        "sent": sent,
        "rejected": rejected,
        "failed": failed,
    }


async def status() -> dict[str, Any]:
    collection = MetaCatalogItem.get_pymongo_collection()
    last = await Setting.get_pymongo_collection().find_one({"key": LAST_SYNC_KEY})
    errors = [
        {"id": row["retailerId"], "productId": row.get("productId"), "error": row.get("error")}
        async for row in collection.find({"error": {"$nin": [None, ""]}}).limit(50)
    ]
    return {
        "configured": configured(),
        "catalogId": _config()["catalog_id"] or None,
        "feedUrl": f"{site_url()}/api/feeds/meta-catalog.csv",
        "live": await collection.count_documents({"live": True}),
        "pending": await collection.count_documents({"dirty": True}),
        "errors": errors,
        "lastFullSync": (last or {}).get("value"),
    }


async def meta_catalog_sync_loop(stop_event: asyncio.Event, interval_seconds: float = TICK_SECONDS) -> None:
    if not configured():
        logger.info("Meta catalog push is off (META_CATALOG_ID / token not set); the CSV feed still works")
        return
    last_full: datetime | None = None
    watermark: datetime | None = None
    while not stop_event.is_set():
        started = datetime.utcnow()
        try:
            full = last_full is None or started - last_full >= FULL_SYNC_EVERY
            result = await sync_once(since=None if full else watermark)
            if full:
                last_full = started
            watermark = started - WATERMARK_OVERLAP
            if result.get("upserts") or result.get("deletes"):
                logger.info("Meta catalog sync: %s", result)
        except Exception:  # never let the loop die
            logger.exception("Meta catalog sync failed")
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval_seconds)
        except asyncio.TimeoutError:
            continue
