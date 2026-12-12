"""Policy pages the admin edits under Settings → Policies.

Three pages are built in and keep their long-standing URLs (Razorpay and the
footer link to them): privacy, terms, and returns & shipping. Until an admin
saves one, it is served from the HTML shipped in policy_defaults/. Saving
stores a PolicyPage; "reset" deletes it and the default comes back. Built-in
pages can't be deleted or unpublished: payment gateways and Indian e-commerce
rules expect them to be reachable.

Admins can add more pages; those live at /policies/<slug>.
"""

from __future__ import annotations

import html
import re
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from app.documents import PolicyPage
from app.services.html_sanitize import sanitize_rich_text

DEFAULTS_DIR = Path(__file__).parent / "policy_defaults"

BUILT_IN: dict[str, dict[str, Any]] = {
    "privacy-policy": {
        "title": "Privacy Policy",
        "path": "/privacy-policy",
        "metaDescription": "Urban Aana privacy policy for customers in India — data collection, use, rights, and contact.",
        "position": 0,
    },
    "terms-and-conditions": {
        "title": "Terms and Conditions",
        "path": "/terms-and-conditions",
        "metaDescription": "Terms and conditions for shopping on Urban Aana — orders, payments, liability, and Indian governing law.",
        "position": 1,
    },
    "return-refund": {
        "title": "Returns & Shipping",
        "path": "/return-refund",
        "metaDescription": "Urban Aana shipping, returns, and refund policy for customers in India.",
        "position": 2,
    },
}

# Paths under /policies/ that are not page slugs, plus existing top-level pages.
RESERVED_SLUGS = {"new", "edit", "admin", "api"}

TITLE_MAX = 120
META_MAX = 300
SLUG_MAX = 80
BODY_MAX = 200_000
_SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_EMPTY_PARAGRAPH = re.compile(r"<p>(?:\s|&nbsp;|<br\s*/?>)*</p>", re.IGNORECASE)


@lru_cache(maxsize=None)
def default_body(slug: str) -> str:
    path = DEFAULTS_DIR / f"{slug}.html"
    return path.read_text(encoding="utf-8") if path.exists() else ""


def page_path(slug: str) -> str:
    built_in = BUILT_IN.get(slug)
    return built_in["path"] if built_in else f"/policies/{slug}"


def slugify(raw: Any) -> str:
    text = str(raw or "").strip().lower()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return text[:SLUG_MAX].strip("-")


def _clean_body(raw: Any) -> str:
    text = str(raw or "").strip()
    if len(text) > BODY_MAX:
        raise HTTPException(status_code=400, detail="Page content is too long")
    if not text:
        return ""
    cleaned = sanitize_rich_text(text) or ""
    if cleaned == text and "<" not in text:
        # Plain text: escape it and keep the paragraphs.
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
        cleaned = "".join(f"<p>{html.escape(p).replace(chr(10), '<br>')}</p>" for p in paragraphs)
    # The editor leaves empty paragraphs (e.g. a trailing one); they only add gaps.
    cleaned = _EMPTY_PARAGRAPH.sub("", cleaned)
    return cleaned.strip()


def _built_in_default(slug: str) -> dict[str, Any]:
    meta = BUILT_IN[slug]
    return {
        "slug": slug,
        "title": meta["title"],
        "body": default_body(slug),
        "metaDescription": meta["metaDescription"],
        "showInFooter": True,
        "published": True,
        "position": meta["position"],
        "updatedAt": None,
    }


def serialize(page: PolicyPage | dict[str, Any], *, with_body: bool = True) -> dict[str, Any]:
    data = page if isinstance(page, dict) else page.model_dump(exclude={"id", "revision_id"})
    slug = data["slug"]
    updated = data.get("updatedAt")
    out = {
        "slug": slug,
        "title": data.get("title") or "",
        "metaDescription": data.get("metaDescription") or "",
        "showInFooter": bool(data.get("showInFooter", True)),
        "published": bool(data.get("published", True)),
        "position": int(data.get("position") or 0),
        "path": page_path(slug),
        "builtIn": slug in BUILT_IN,
        # False while a built-in page is still the shipped default.
        "customized": not isinstance(page, dict),
        "updatedAt": updated.isoformat() if isinstance(updated, datetime) else None,
    }
    if with_body:
        out["body"] = data.get("body") or ""
    return out


async def _stored(slug: str) -> PolicyPage | None:
    return await PolicyPage.find_one(PolicyPage.slug == slug)


async def list_pages(*, include_unpublished: bool = False, with_body: bool = False) -> list[dict[str, Any]]:
    stored = await PolicyPage.find_all().to_list()
    by_slug = {p.slug: p for p in stored}
    pages: list[PolicyPage | dict[str, Any]] = list(stored)
    pages += [_built_in_default(slug) for slug in BUILT_IN if slug not in by_slug]
    out = [serialize(p, with_body=with_body) for p in pages]
    if not include_unpublished:
        out = [p for p in out if p["published"]]
    return sorted(out, key=lambda p: (p["position"], p["title"].lower()))


async def get_page(slug: str, *, include_unpublished: bool = False) -> dict[str, Any] | None:
    slug = str(slug or "").strip().lower()
    page = await _stored(slug)
    if page is None:
        return serialize(_built_in_default(slug)) if slug in BUILT_IN else None
    data = serialize(page)
    if not data["published"] and not include_unpublished:
        return None
    return data


def _check_slug(slug: str) -> str:
    if not slug or not _SLUG.match(slug) or len(slug) > SLUG_MAX:
        raise HTTPException(status_code=400, detail="URL handle may use lowercase letters, numbers and hyphens")
    if slug in RESERVED_SLUGS:
        raise HTTPException(status_code=400, detail="That URL handle is reserved; choose another")
    return slug


def _apply_fields(page: PolicyPage, body: dict[str, Any], *, built_in: bool) -> None:
    if "title" in body:
        title = str(body.get("title") or "").strip()
        if not title:
            raise HTTPException(status_code=400, detail="Title is required")
        page.title = title[:TITLE_MAX]
    if "body" in body:
        page.body = _clean_body(body.get("body"))
    if "metaDescription" in body:
        page.metaDescription = str(body.get("metaDescription") or "").strip()[:META_MAX]
    if "showInFooter" in body:
        page.showInFooter = bool(body.get("showInFooter"))
    if "published" in body:
        published = bool(body.get("published"))
        if built_in and not published:
            raise HTTPException(status_code=400, detail="Built-in policy pages must stay published")
        page.published = published
    if not page.body.strip():
        raise HTTPException(status_code=400, detail="Page content is required")


async def create_page(body: dict[str, Any]) -> dict[str, Any]:
    body = body or {}
    slug = _check_slug(slugify(body.get("slug") or body.get("title")))
    if slug in BUILT_IN or await _stored(slug):
        raise HTTPException(status_code=409, detail="A page with this URL handle already exists")
    last = await PolicyPage.find_all().sort("-position").first_or_none()
    top = max([m["position"] for m in BUILT_IN.values()] + ([last.position] if last else []))
    page = PolicyPage(slug=slug, title="", position=top + 1)
    _apply_fields(page, {"title": body.get("title"), "body": body.get("body"), **_optional(body)}, built_in=False)
    await page.insert()
    return serialize(page)


def _optional(body: dict[str, Any]) -> dict[str, Any]:
    return {k: body[k] for k in ("metaDescription", "showInFooter", "published") if k in body}


async def update_page(slug: str, body: dict[str, Any]) -> dict[str, Any]:
    body = body or {}
    slug = str(slug or "").strip().lower()
    built_in = slug in BUILT_IN
    page = await _stored(slug)
    if page is None:
        if not built_in:
            raise HTTPException(status_code=404, detail="Page not found")
        # First edit of a built-in page: start from the shipped default.
        default = _built_in_default(slug)
        page = PolicyPage(**{k: default[k] for k in ("slug", "title", "body", "metaDescription", "position")})

    new_slug = body.get("slug")
    if new_slug is not None and slugify(new_slug) != slug:
        if built_in:
            raise HTTPException(status_code=400, detail="Built-in pages keep their URL")
        new_slug = _check_slug(slugify(new_slug))
        if new_slug in BUILT_IN or await _stored(new_slug):
            raise HTTPException(status_code=409, detail="A page with this URL handle already exists")
        page.slug = new_slug

    _apply_fields(page, body, built_in=built_in)
    page.updatedAt = datetime.utcnow()
    await page.save()
    return serialize(page)


async def delete_page(slug: str) -> dict[str, Any]:
    """Delete a custom page, or reset a built-in one to its shipped default."""
    slug = str(slug or "").strip().lower()
    page = await _stored(slug)
    if slug in BUILT_IN:
        if page is not None:
            await page.delete()
        return {"reset": True, "page": serialize(_built_in_default(slug))}
    if page is None:
        raise HTTPException(status_code=404, detail="Page not found")
    await page.delete()
    return {"deleted": True}
