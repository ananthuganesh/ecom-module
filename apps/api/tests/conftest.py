from __future__ import annotations

import os

os.environ["ENVIRONMENT"] = "test"
os.environ["NODE_ENV"] = "test"
os.environ["JWT_SECRET"] = "unit-test-jwt-secret-value-32chars+"
os.environ["RAZORPAY_WEBHOOK_SECRET"] = "whsec_test_secret"
os.environ["RAZORPAY_LIVE_API_KEY"] = "rzp_test_key"
os.environ["RAZORPAY_LIVE_KEY_SECRET"] = "rzp_test_secret"
os.environ["ALLOWED_ORIGINS"] = "http://test.local"
os.environ["MONGO_URI"] = "mongodb://127.0.0.1:27017/urbanaana_test"
# The root .env's DSN would otherwise report test requests to the live Sentry project.
os.environ["SENTRY_DSN"] = ""
# Real keys in the repo .env must not switch on the bot check in tests.
os.environ["TURNSTILE_SITE_KEY"] = ""
os.environ["TURNSTILE_SECRET_KEY"] = ""
os.environ["CONTACT_DAILY_CAP"] = "100"
# A real WhatsApp token in the repo .env must never send from tests.
for _key in ("WHATSAPP_ACCESS_TOKEN", "WHATSAPP_PHONE_NUMBER_ID", "WHATSAPP_WABA_ID", "WHATSAPP_APP_SECRET", "WHATSAPP_VERIFY_TOKEN"):
    os.environ[_key] = ""

from app.config import get_settings

get_settings.cache_clear()

import pytest
from mongomock_motor import AsyncMongoMockClient

from app.db import close_db, init_db


def _create_indexes_keeping_partial_filters(self, indexes, session=None):
    """mongomock's create_indexes drops partialFilterExpression (Atlas honours it).

    Order.orderNumber relies on a partial unique index so unpaid, unnumbered
    orders don't collide on null; without this the test DB would reject them.
    """
    return [
        self.create_index(
            index.document["key"].items(),
            session=session,
            expireAfterSeconds=index.document.get("expireAfterSeconds"),
            unique=index.document.get("unique", False),
            sparse=index.document.get("sparse", False),
            name=index.document.get("name"),
            partialFilterExpression=index.document.get("partialFilterExpression"),
        )
        for index in indexes
    ]


import mongomock.collection  # noqa: E402

mongomock.collection.Collection.create_indexes = _create_indexes_keeping_partial_filters


@pytest.fixture
async def db():
    client = AsyncMongoMockClient()
    await init_db(client=client, db_name="urbanaana_test")
    try:
        yield client
    finally:
        await close_db()


class FakeGraph:
    """Stands in for Meta's Graph API: records sends, returns queued responses."""

    def __init__(self):
        self.calls: list[dict] = []
        self.responses: list[tuple[int, dict]] = []  # for POST sends, in order
        self.templates: list[dict] = []
        self._n = 0

    async def __call__(self, method, path, *, params=None, json=None):
        self.calls.append({"method": method, "path": path, "params": params, "json": json})
        if method == "GET" and path.endswith("message_templates"):
            return 200, {"data": self.templates}
        if method == "GET":
            return 200, {"display_phone_number": "+91 90000 00000", "verified_name": "Urban Aana", "quality_rating": "GREEN"}
        if self.responses:
            return self.responses.pop(0)
        self._n += 1
        return 200, {"messages": [{"id": f"wamid.test{self._n}"}]}

    @property
    def sends(self) -> list[dict]:
        return [c["json"] for c in self.calls if c["method"] == "POST"]


@pytest.fixture
def wa_graph(monkeypatch):
    """WhatsApp configured, with the Graph API faked."""
    from app.services import whatsapp

    fake = FakeGraph()
    monkeypatch.setattr(
        whatsapp,
        "credentials",
        lambda: {"token": "EAAG-test", "phoneNumberId": "1234567890", "wabaId": "999", "version": "v23.0"},
    )
    monkeypatch.setattr(whatsapp, "app_secret", lambda: "wa-app-secret")
    monkeypatch.setattr(whatsapp, "verify_token", lambda: "wa-verify-token")
    monkeypatch.setattr(whatsapp, "_graph", fake)
    monkeypatch.setattr(whatsapp, "_last_auto_sync", None)
    return fake
