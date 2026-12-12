"""Policy pages: public reads for the storefront, CRUD for Settings → Policies."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.deps import AdminUser
from app.services import policy_pages as svc

router = APIRouter(prefix="/api/policies", tags=["policies"])
admin_router = APIRouter(prefix="/api/admin/policies", tags=["admin-policies"])


@router.get("")
async def public_policy_links():
    """Published pages without their content: footer links and the sitemap."""
    pages = await svc.list_pages()
    return {
        "pages": [
            {k: p[k] for k in ("slug", "title", "path", "showInFooter", "updatedAt")}
            for p in pages
        ]
    }


@router.get("/{slug}")
async def public_policy_page(slug: str):
    page = await svc.get_page(slug)
    if page is None:
        raise HTTPException(status_code=404, detail="Page not found")
    return page


@admin_router.get("")
async def admin_list_policies(_: AdminUser):
    return {"pages": await svc.list_pages(include_unpublished=True)}


@admin_router.post("", status_code=201)
async def admin_create_policy(body: dict, _: AdminUser):
    return await svc.create_page(body)


@admin_router.get("/{slug}")
async def admin_get_policy(slug: str, _: AdminUser):
    page = await svc.get_page(slug, include_unpublished=True)
    if page is None:
        raise HTTPException(status_code=404, detail="Page not found")
    return page


@admin_router.put("/{slug}")
async def admin_update_policy(slug: str, body: dict, _: AdminUser):
    return await svc.update_page(slug, body)


@admin_router.delete("/{slug}")
async def admin_delete_policy(slug: str, _: AdminUser):
    return await svc.delete_page(slug)
