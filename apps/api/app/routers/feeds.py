"""Product feeds for ad platforms, plus the admin view of the Meta catalog sync."""

from fastapi import APIRouter
from fastapi.responses import Response

from app.deps import AdminUser
from app.services import meta_catalog

router = APIRouter(prefix="/api/feeds", tags=["feeds"])
admin_router = APIRouter(prefix="/api/admin/meta-catalog", tags=["admin"])


@router.get("/meta-catalog.csv")
async def meta_catalog_feed():
    """Scheduled feed for Commerce Manager → Data sources → Data feed."""
    return Response(
        content=await meta_catalog.feed_csv(),
        media_type="text/csv; charset=utf-8",
        headers={"Cache-Control": "public, max-age=300"},
    )


@admin_router.get("/status")
async def meta_catalog_status(_: AdminUser):
    return await meta_catalog.status()


@admin_router.post("/sync")
async def meta_catalog_resync(_: AdminUser):
    """Reconcile the whole catalog now instead of waiting for the next full pass."""
    return await meta_catalog.sync_once(since=None)
