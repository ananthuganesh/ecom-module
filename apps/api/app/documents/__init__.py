from datetime import datetime, timezone
from typing import Any, Optional

from beanie import Document, Indexed
from bson import ObjectId
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pymongo import IndexModel


def _as_optional_str(value: Any) -> str | None:
    """Atlas docs mix string slugs and ObjectId refs — always expose strings."""
    if value is None:
        return None
    if isinstance(value, ObjectId):
        return str(value)
    return str(value)


class MongoModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True, arbitrary_types_allowed=True, extra="ignore")


class Address(MongoModel):
    id: str = ""
    label: str = ""
    name: str = ""
    phone: str = ""
    house: str = ""
    city: str = ""
    state: str = ""
    pincode: str = ""
    country: str = "India"
    isDefault: bool = False


class User(Document):
    model_config = ConfigDict(populate_by_name=True, arbitrary_types_allowed=True, extra="ignore")

    name: str
    firstName: Optional[str] = None
    lastName: Optional[str] = None
    email: Optional[Indexed(str, unique=True)] = None  # type: ignore[valid-type]
    phone: Optional[str] = None
    password: Optional[str] = None
    addresses: list[Address] = Field(default_factory=list)
    cartId: Optional[Any] = None
    # Legacy flags — staff live in `admins` now. Kept for migration / old docs only.
    isAdmin: bool = False
    roleId: Optional[str] = None
    gstin: Optional[str] = None
    stateCode: Optional[str] = None
    emailSubscribed: bool = True
    whatsappSubscribed: bool = True
    # 12-digit public id for admin filters/URLs (separate from Mongo _id)
    customerUrlId: Optional[str] = None
    createdAt: datetime = Field(default_factory=datetime.utcnow)
    updatedAt: datetime = Field(default_factory=datetime.utcnow)

    class Settings:
        name = "users"
        indexes = [
            # Non-unique: imported/guest data has duplicate and null phones.
            IndexModel([("phone", 1)]),
            IndexModel([("customerUrlId", 1)], unique=True, sparse=True),
        ]


class LoginOtp(Document):
    """Hashed 6-digit email OTP for customer passwordless sign-in."""

    model_config = ConfigDict(populate_by_name=True, arbitrary_types_allowed=True, extra="ignore")

    email: Indexed(str, unique=True)  # type: ignore[valid-type]
    codeHash: str
    expiresAt: datetime
    attempts: int = 0
    createdAt: datetime = Field(default_factory=datetime.utcnow)

    class Settings:
        name = "login_otps"
        indexes = [
            IndexModel([("expiresAt", 1)], expireAfterSeconds=0),
        ]


class AdminAccount(Document):
    """Staff / admin panel accounts — separate from storefront customers (`users`)."""

    model_config = ConfigDict(populate_by_name=True, arbitrary_types_allowed=True, extra="ignore")

    name: str
    email: Optional[Indexed(str, unique=True)] = None  # type: ignore[valid-type]
    phone: Optional[str] = None
    password: Optional[str] = None
    # True = owner / full Admin role (wildcard permissions)
    isAdmin: bool = False
    roleId: Optional[str] = None
    createdAt: datetime = Field(default_factory=datetime.utcnow)
    updatedAt: datetime = Field(default_factory=datetime.utcnow)

    class Settings:
        name = "admins"
        indexes = [
            IndexModel([("email", 1)], unique=True, sparse=True),
            IndexModel([("roleId", 1)]),
        ]


class Pricing(MongoModel):
    buyingPrice: Optional[float] = None
    mrp: Optional[float] = None
    sellingPrice: Optional[float] = None
    offerPrice: Optional[float] = None


class ProductSale(MongoModel):
    """Scheduled sale price. While ``live``, pricing.sellingPrice holds ``price`` and
    ``regularPrice`` keeps the pre-sale price to restore — see services/sale_pricing."""

    price: Optional[float] = None
    startsAt: Optional[datetime] = None
    endsAt: Optional[datetime] = None
    # Optional daily flash window, "HH:MM" in India time — the price is on only
    # between these each day, inside startsAt..endsAt.
    dailyStart: Optional[str] = None
    dailyEnd: Optional[str] = None
    live: bool = False
    regularPrice: Optional[float] = None
    # While live: when this stretch of the sale stops (today's window close or
    # endsAt, whichever is first). Drives the storefront countdown.
    liveUntil: Optional[datetime] = None


class Variant(MongoModel):
    color: str = ""
    size: str = ""
    customName: str = ""  # e.g. Material, Style
    customValue: str = ""
    quantity: int = 0
    sku: Optional[str] = None
    barcode: Optional[str] = None
    images: list[str] = Field(default_factory=list)


class TaxClass(Document):
    name: str
    rate: float = 0
    description: Optional[str] = None
    isActive: bool = True
    isDefault: bool = False
    createdAt: datetime = Field(default_factory=datetime.utcnow)
    updatedAt: datetime = Field(default_factory=datetime.utcnow)

    class Settings:
        name = "taxclasses"


class Product(Document):
    model_config = ConfigDict(populate_by_name=True, arbitrary_types_allowed=True, extra="ignore")

    productId: Optional[str] = None
    # 12-digit public id used in admin URLs
    productUrlId: Optional[str] = None
    product: Optional[str] = None
    productName: Optional[str] = None
    name: Optional[str] = None
    slug: Optional[str] = None
    category: Optional[str] = None
    # Category (collection) ids, as strings — a product can sit in several.
    collections: list[str] = Field(default_factory=list)
    type: Optional[str] = None
    brand: Optional[str] = None
    description: Optional[str] = None
    stone: Optional[str] = None
    gender: Optional[str] = None
    # Apparel attributes (product-level filters / PDP specs)
    fit: Optional[str] = None
    fabric: Optional[str] = None
    neckType: Optional[str] = None
    color: Optional[str] = None  # legacy single color
    colors: list[str] = Field(default_factory=list)
    pattern: Optional[str] = None
    sleeveType: Optional[str] = None
    pricing: Optional[Pricing] = None
    price: Optional[float] = None
    sale: Optional[ProductSale] = None
    variants: list[Variant] = Field(default_factory=list)
    thumbnails: list[str] = Field(default_factory=list)
    totalStock: int = 0
    # Manual storefront position, lowest first. Products without one sort ahead
    # of ordered products, newest first, so a new arrival leads until placed.
    sortOrder: Optional[int] = None
    status: str = "active"
    # Storefront card badge: new_arrival | trending | best_seller
    badge: Optional[str] = None
    hsnCode: Optional[str] = None
    taxClassId: Optional[str] = None
    priceTaxMode: Optional[str] = "inclusive"
    lowStockThreshold: Optional[int] = None
    metaTitle: Optional[str] = None
    metaDescription: Optional[str] = None
    # Denormalised from published reviews so listings and JSON-LD need no join.
    ratingAverage: float = 0
    ratingCount: int = 0
    createdAt: datetime = Field(default_factory=datetime.utcnow)
    updatedAt: datetime = Field(default_factory=datetime.utcnow)

    @field_validator(
        "category",
        "type",
        "brand",
        "productId",
        "productUrlId",
        "slug",
        "stone",
        "gender",
        "fit",
        "fabric",
        "neckType",
        "color",
        "pattern",
        "sleeveType",
        "taxClassId",
        "hsnCode",
        mode="before",
    )
    @classmethod
    def coerce_id_fields(cls, value: Any) -> str | None:
        return _as_optional_str(value)

    @model_validator(mode="before")
    @classmethod
    def map_legacy_subcategory(cls, data: Any) -> Any:
        if isinstance(data, dict):
            out = dict(data)
            if not out.get("type") and out.get("subcategory") is not None:
                out["type"] = out.get("subcategory")
            out.pop("subcategory", None)
            # Normalize colors[] from colors or legacy color
            raw_colors = out.get("colors")
            colors: list[str] = []
            if isinstance(raw_colors, list):
                for item in raw_colors:
                    name = " ".join(str(item or "").strip().split())
                    if name and name.lower() not in {c.lower() for c in colors}:
                        colors.append(name)
            legacy = " ".join(str(out.get("color") or "").strip().split())
            if legacy and legacy.lower() not in {c.lower() for c in colors}:
                colors.insert(0, legacy)
            out["colors"] = colors
            out["color"] = colors[0] if colors else None
            return out
        return data

    @field_validator("description", mode="before")
    @classmethod
    def sanitize_description(cls, value: Any) -> str | None:
        from app.services.html_sanitize import sanitize_rich_text

        return sanitize_rich_text(value)

    @field_validator("collections", mode="before")
    @classmethod
    def coerce_collection_ids(cls, value: Any) -> list[str]:
        if not isinstance(value, list):
            return []
        return list(dict.fromkeys(str(v) for v in value if v))

    @field_validator("totalStock", mode="before")
    @classmethod
    def coerce_stock(cls, value: Any) -> int:
        try:
            return int(value or 0)
        except (TypeError, ValueError):
            return 0

    class Settings:
        name = "products"
        indexes = [
            IndexModel([("slug", 1)], sparse=True),
            # Storefront listing order.
            IndexModel([("sortOrder", 1), ("createdAt", -1)]),
            IndexModel([("productUrlId", 1)], unique=True, sparse=True),
            IndexModel([("createdAt", -1)]),
            IndexModel([("collections", 1)]),
        ]


class OrderItem(MongoModel):
    productId: Optional[Any] = None
    productName: Optional[str] = None
    image: Optional[str] = None
    color: str = ""
    size: str = ""
    quantity: int = 1
    price: float = 0


class Order(Document):
    model_config = ConfigDict(populate_by_name=True, arbitrary_types_allowed=True, extra="ignore")

    customerId: Optional[Any] = None
    cartId: Optional[Any] = None
    orderNumber: Optional[str] = None
    # 12-digit public id used in admin URLs (separate from display orderNumber like UA1000)
    orderUrlId: Optional[str] = None
    items: list[OrderItem] = Field(default_factory=list)
    shippingAddress: dict = Field(default_factory=dict)
    status: str = "order placed"
    total: float = 0
    discount: float = 0
    discountAmount: float = 0
    finalPrice: float = 0
    deliveryAmount: float = 0
    # DTDC Surface 7D estimated courier cost (admin Est. Cost) — not customer deliveryAmount
    dtdcEstCost: Optional[float] = None
    isGift: bool = False
    giftFee: float = 0
    giftMessage: str = ""
    couponCode: Optional[str] = None
    paymentMethod: Optional[str] = "razorpay"
    paymentStatus: Optional[str] = None
    transactionDetails: dict = Field(default_factory=dict)
    razorpayOrderId: Optional[str] = None
    razorpayPaymentId: Optional[str] = None
    awb: Optional[str] = None
    courier: Optional[str] = None
    # Normalized carrier code ("dtdc" / "delhivery") used to route track/cancel/label
    # calls. `courier` stays the human label the carrier API reports back.
    carrier: Optional[str] = None
    shippingStatus: Optional[str] = None
    invoiceId: Optional[str] = None
    invoiceNumber: Optional[str] = None
    isDelivered: bool = False
    deliveredAt: Optional[datetime] = None
    deliveryDate: Optional[datetime] = None
    archived: bool = False
    createdAt: datetime = Field(default_factory=datetime.utcnow)
    updatedAt: datetime = Field(default_factory=datetime.utcnow)
    attribution: Optional[dict] = None

    @field_validator("paymentMethod", "paymentStatus", "status", "couponCode", mode="before")
    @classmethod
    def coerce_optional_str(cls, value: Any) -> str | None:
        return _as_optional_str(value)

    @field_validator("finalPrice", "total", "discount", "discountAmount", "deliveryAmount", "giftFee", mode="before")
    @classmethod
    def coerce_float(cls, value: Any) -> float:
        try:
            return float(value or 0)
        except (TypeError, ValueError):
            return 0.0

    class Settings:
        name = "orders"
        indexes = [
            IndexModel([("customerId", 1), ("createdAt", -1)]),
            IndexModel([("status", 1), ("createdAt", -1)]),
            IndexModel([("razorpayOrderId", 1)], sparse=True),
            # Partial, not sparse: unpaid checkouts carry orderNumber=None, and a
            # sparse index still indexes nulls, so two of them would collide.
            IndexModel(
                [("orderNumber", 1)],
                name="orderNumber_1",
                unique=True,
                partialFilterExpression={"orderNumber": {"$type": "string"}},
            ),
            IndexModel([("orderUrlId", 1)], unique=True, sparse=True),
            IndexModel([("createdAt", -1)]),
        ]


class Category(Document):
    """A storefront collection (/collections/{slug}). Products join via Product.collections."""

    model_config = ConfigDict(populate_by_name=True, arbitrary_types_allowed=True, extra="ignore")

    name: str
    slug: Optional[str] = None
    parent: Optional[Any] = None
    description: Optional[str] = None
    image: Optional[str] = None
    isActive: bool = True
    metaTitle: Optional[str] = None
    metaDescription: Optional[str] = None
    # None = manual (products join via Product.collections). Otherwise an
    # automatic rule from services/collection_rules.py: new_arrivals | best_sellers.
    rule: Optional[str] = None
    ruleLimit: int = 24
    ruleDays: int = 60
    createdAt: datetime = Field(default_factory=datetime.utcnow)
    updatedAt: datetime = Field(default_factory=datetime.utcnow)

    class Settings:
        name = "categories"
        indexes = [IndexModel([("slug", 1)], sparse=True)]


class Brand(Document):
    name: str
    slug: Optional[str] = None
    description: Optional[str] = None
    isActive: bool = True

    class Settings:
        name = "brands"


class Coupon(Document):
    name: Optional[str] = None
    code: Indexed(str, unique=True)  # type: ignore[valid-type]
    # order | products | bxgy
    kind: str = "order"
    # percentage | fixed
    discountType: str = "percentage"
    discountValue: float = 0
    minOrderAmount: float = 0
    maxDiscount: Optional[float] = None
    usageLimit: Optional[int] = None
    usedCount: int = 0
    expiryDate: Optional[datetime] = None
    status: str = "active"
    # Amount off products — target specific products
    productIds: list[str] = Field(default_factory=list)
    # Buy X get Y
    buyQuantity: int = 1
    getQuantity: int = 1
    getDiscountPercent: float = 100.0
    buyProductIds: list[str] = Field(default_factory=list)
    getProductIds: list[str] = Field(default_factory=list)
    # Opt-in: listed (with its code) in "Active offers" on product pages it applies to.
    showOnProduct: bool = False
    badge: Optional[str] = None

    # ── Shopify-style rules. Defaults keep coupons saved before these existed
    # behaving exactly as they did. ──
    # Amount off products: target products or collections (Category ids).
    appliesTo: str = "products"  # products | collections
    collectionIds: list[str] = Field(default_factory=list)
    # Fixed amount off products: once per order (legacy) or off each eligible item.
    oncePerOrder: bool = True
    # Minimum purchase: none | amount (minOrderAmount) | quantity (minQuantity).
    minRequirement: Optional[str] = None
    minQuantity: int = 0
    # Eligibility: all | customers (customerIds — User ids, matched by phone/email for guests).
    eligibility: str = "all"
    customerIds: list[str] = Field(default_factory=list)
    oncePerCustomer: bool = False
    # Schedule: active from startsAt (None = immediately) until expiryDate (None = no end).
    startsAt: Optional[datetime] = None
    tags: list[str] = Field(default_factory=list)
    # Buy X get Y
    buyRequirement: str = "quantity"  # quantity | amount
    buyAmount: float = 0
    buyAppliesTo: str = "products"  # products | collections
    buyCollectionIds: list[str] = Field(default_factory=list)
    getAppliesTo: str = "products"  # products | collections
    getCollectionIds: list[str] = Field(default_factory=list)
    getValueType: str = "percentage"  # percentage | amount | free
    getAmountOff: float = 0
    maxUsesPerOrder: Optional[int] = None
    # ── Automatic discounts, combinations, free shipping ──
    # code: shopper types `code` | automatic: applies by itself; `name` is the title
    # shoppers see, `code` is an internal unique id ("AUTO-…").
    method: str = "code"
    # Which other discount classes this one may stack with (both sides must allow it).
    combinesWithProduct: bool = False
    combinesWithOrder: bool = False
    combinesWithShipping: bool = False
    # Free shipping (kind "shipping"): skip delivery fees above this amount; None = any fee.
    maxShippingRate: Optional[float] = None

    @field_validator("maxShippingRate", mode="before")
    @classmethod
    def blank_rate_is_none(cls, value: Any) -> float | None:
        if value in ("", None):
            return None
        try:
            return max(0.0, float(value))
        except (TypeError, ValueError):
            return None

    @field_validator("usageLimit", "maxUsesPerOrder", mode="before")
    @classmethod
    def zero_limit_is_unlimited(cls, value: Any) -> int | None:
        # The admin form shows a blank limit as "Unlimited", so 0 means the same.
        try:
            limit = int(value)
        except (TypeError, ValueError):
            return None
        return limit if limit > 0 else None

    @field_validator(
        "productIds", "buyProductIds", "getProductIds", "collectionIds",
        "buyCollectionIds", "getCollectionIds", "customerIds", mode="before",
    )
    @classmethod
    def coerce_id_list(cls, value: Any) -> list[str]:
        if not isinstance(value, list):
            return []
        return list(dict.fromkeys(str(v) for v in value if v))

    @field_validator("tags", mode="before")
    @classmethod
    def coerce_tags(cls, value: Any) -> list[str]:
        if not isinstance(value, list):
            return []
        out: list[str] = []
        for v in value:
            tag = " ".join(str(v or "").split())[:40]
            if tag and tag.lower() not in {t.lower() for t in out}:
                out.append(tag)
        return out[:20]

    @field_validator("discountValue", "minOrderAmount", "buyAmount", "getAmountOff", mode="before")
    @classmethod
    def coerce_money(cls, value: Any) -> float:
        try:
            return max(0.0, float(value or 0))
        except (TypeError, ValueError):
            return 0.0

    @field_validator("minQuantity", mode="before")
    @classmethod
    def coerce_min_quantity(cls, value: Any) -> int:
        try:
            return max(0, int(value or 0))
        except (TypeError, ValueError):
            return 0

    @field_validator("startsAt", "expiryDate", mode="before")
    @classmethod
    def naive_utc_date(cls, value: Any) -> Any:
        """Store plain UTC (as Mongo returns it) so comparisons with utcnow() work."""
        if value in ("", None):
            return None
        if isinstance(value, str):
            try:
                value = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
            except ValueError:
                return value  # let pydantic report it
        if isinstance(value, datetime) and value.tzinfo is not None:
            value = value.astimezone(timezone.utc).replace(tzinfo=None)
        return value

    class Settings:
        name = "coupons"


class Warehouse(Document):
    name: str
    code: Indexed(str, unique=True)  # type: ignore[valid-type]
    addressLine1: Optional[str] = None
    city: Optional[str] = None
    stateName: Optional[str] = None
    stateCode: Optional[str] = None
    pincode: Optional[str] = None
    isDefault: bool = False
    isActive: bool = True
    createdAt: datetime = Field(default_factory=datetime.utcnow)
    updatedAt: datetime = Field(default_factory=datetime.utcnow)

    class Settings:
        name = "warehouses"


class StockBalance(Document):
    productId: str
    warehouseId: str
    variantSku: str = ""
    quantity: int = 0
    reserved: int = 0
    updatedAt: datetime = Field(default_factory=datetime.utcnow)

    class Settings:
        name = "stockbalances"
        indexes = [
            IndexModel(
                [("productId", 1), ("warehouseId", 1), ("variantSku", 1)],
                unique=True,
            ),
        ]


class StockMovement(Document):
    productId: str
    warehouseId: str
    variantSku: str = ""
    quantity: int = 0  # signed
    type: str = "adjustment"
    reason: Optional[str] = None
    referenceType: Optional[str] = None
    referenceId: Optional[str] = None
    balanceAfter: int = 0
    createdAt: datetime = Field(default_factory=datetime.utcnow)
    createdBy: Optional[str] = None

    class Settings:
        name = "stockmovements"
        indexes = [
            IndexModel([("createdAt", -1)]),
            IndexModel([("productId", 1), ("createdAt", -1)]),
            IndexModel([("warehouseId", 1), ("createdAt", -1)]),
        ]


class AbandonedCheckout(Document):
    userId: Optional[Any] = None
    guestId: Optional[str] = None
    items: list[dict] = Field(default_factory=list)
    totalAmount: float = 0
    customerDetails: dict = Field(default_factory=dict)
    status: str = "abandoned"
    orderId: Optional[Any] = None
    lastActivityAt: datetime = Field(default_factory=datetime.utcnow)
    recoveryToken: Optional[str] = None
    recoveryTokenExpiresAt: Optional[datetime] = None
    recoverySentAt: Optional[datetime] = None
    recoveryLastResult: Optional[dict] = None
    recoveredAt: Optional[datetime] = None

    class Settings:
        name = "abandonedcheckouts"
        indexes = [
            IndexModel([("userId", 1), ("status", 1)]),
            IndexModel([("guestId", 1), ("status", 1)]),
            IndexModel([("lastActivityAt", -1)]),
            IndexModel([("recoveryToken", 1)], unique=True, sparse=True),
        ]


class Setting(Document):
    key: Indexed(str, unique=True)  # type: ignore[valid-type]
    value: Any = None

    class Settings:
        name = "settings"


class PaymentTransaction(Document):
    orderId: Any
    userId: Any
    razorpayOrderId: Optional[str] = None
    razorpayPaymentId: Optional[str] = None
    amountInPaise: int = 0
    currency: str = "INR"
    status: str = "created"
    webhookPayload: Optional[dict] = None
    failureReason: Optional[str] = None
    createdAt: datetime = Field(default_factory=datetime.utcnow)
    updatedAt: datetime = Field(default_factory=datetime.utcnow)

    class Settings:
        name = "paymenttransactions"
        indexes = [
            IndexModel([("razorpayOrderId", 1)], unique=True, sparse=True),
            IndexModel([("orderId", 1), ("status", 1)]),
        ]


class LineItem(MongoModel):
    productId: Optional[str] = None
    productName: str = ""
    variantSku: str = ""
    hsnCode: Optional[str] = None
    quantity: float = 0
    unitPrice: float = 0
    # Share of an order-level coupon taken off this line before GST (Sec 15(3)(a)).
    discountAmount: float = 0
    taxRate: float = 0
    taxableAmount: float = 0
    taxAmount: float = 0
    totalAmount: float = 0


class Supplier(Document):
    name: str
    gstin: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    addressLine1: Optional[str] = None
    city: Optional[str] = None
    stateName: Optional[str] = None
    stateCode: Optional[str] = None
    pincode: Optional[str] = None
    notes: Optional[str] = None
    isActive: bool = True
    createdAt: datetime = Field(default_factory=datetime.utcnow)
    updatedAt: datetime = Field(default_factory=datetime.utcnow)

    class Settings:
        name = "suppliers"


class PurchaseOrder(Document):
    number: Indexed(str, unique=True)  # type: ignore[valid-type]
    supplierId: str
    warehouseId: Optional[str] = None
    status: str = "draft"  # draft | ordered | partial | received | cancelled
    items: list[LineItem] = Field(default_factory=list)
    notes: Optional[str] = None
    orderDate: datetime = Field(default_factory=datetime.utcnow)
    expectedDate: Optional[datetime] = None
    subtotal: float = 0
    taxTotal: float = 0
    grandTotal: float = 0
    createdAt: datetime = Field(default_factory=datetime.utcnow)
    updatedAt: datetime = Field(default_factory=datetime.utcnow)

    class Settings:
        name = "purchaseorders"


class GoodsReceipt(Document):
    number: Indexed(str, unique=True)  # type: ignore[valid-type]
    purchaseOrderId: Optional[str] = None
    supplierId: Optional[str] = None
    warehouseId: str
    status: str = "posted"  # draft | posted
    items: list[LineItem] = Field(default_factory=list)
    notes: Optional[str] = None
    receivedAt: datetime = Field(default_factory=datetime.utcnow)
    createdAt: datetime = Field(default_factory=datetime.utcnow)

    class Settings:
        name = "goodsreceipts"


class PurchaseInvoice(Document):
    number: Indexed(str, unique=True)  # type: ignore[valid-type]
    supplierId: str
    purchaseOrderId: Optional[str] = None
    goodsReceiptId: Optional[str] = None
    status: str = "open"  # open | partial | paid | void
    items: list[LineItem] = Field(default_factory=list)
    subtotal: float = 0
    cgst: float = 0
    sgst: float = 0
    igst: float = 0
    taxTotal: float = 0
    grandTotal: float = 0
    amountPaid: float = 0
    balanceDue: float = 0
    invoiceDate: datetime = Field(default_factory=datetime.utcnow)
    dueDate: Optional[datetime] = None
    notes: Optional[str] = None
    createdAt: datetime = Field(default_factory=datetime.utcnow)

    class Settings:
        name = "purchaseinvoices"


class SalesInvoice(Document):
    number: Indexed(str, unique=True)  # type: ignore[valid-type]
    orderId: Optional[str] = None
    customerId: Optional[str] = None
    customerName: Optional[str] = None
    customerGstin: Optional[str] = None
    customerStateCode: Optional[str] = None
    sellerStateCode: Optional[str] = None
    status: str = "open"  # open | partial | paid | void
    items: list[LineItem] = Field(default_factory=list)
    subtotal: float = 0
    cgst: float = 0
    sgst: float = 0
    igst: float = 0
    taxTotal: float = 0
    grandTotal: float = 0
    amountPaid: float = 0
    balanceDue: float = 0
    isGstInvoice: bool = False
    # Coupon the order was placed with; its value is spread over items[].discountAmount.
    couponCode: Optional[str] = None
    invoiceDate: datetime = Field(default_factory=datetime.utcnow)
    notes: Optional[str] = None
    createdAt: datetime = Field(default_factory=datetime.utcnow)

    class Settings:
        name = "salesinvoices"


class CreditNote(Document):
    number: Indexed(str, unique=True)  # type: ignore[valid-type]
    salesInvoiceId: Optional[str] = None
    orderId: Optional[str] = None
    customerId: Optional[str] = None
    reason: Optional[str] = None
    items: list[LineItem] = Field(default_factory=list)
    subtotal: float = 0
    cgst: float = 0
    sgst: float = 0
    igst: float = 0
    taxTotal: float = 0
    grandTotal: float = 0
    status: str = "posted"
    createdAt: datetime = Field(default_factory=datetime.utcnow)

    class Settings:
        name = "creditnotes"


class SalesReturn(Document):
    number: Indexed(str, unique=True)  # type: ignore[valid-type]
    orderId: Optional[str] = None
    salesInvoiceId: Optional[str] = None
    warehouseId: Optional[str] = None
    customerId: Optional[str] = None
    items: list[LineItem] = Field(default_factory=list)
    reason: Optional[str] = None
    restock: bool = True
    status: str = "posted"
    createdAt: datetime = Field(default_factory=datetime.utcnow)

    class Settings:
        name = "salesreturns"


class PartyPayment(Document):
    number: Indexed(str, unique=True)  # type: ignore[valid-type]
    partyType: str  # customer | supplier
    partyId: str
    partyName: Optional[str] = None
    direction: str  # in | out  (in = received from customer, out = paid to supplier)
    amount: float = 0
    method: str = "cash"  # cash | bank | upi | card | online | other
    reference: Optional[str] = None
    invoiceType: Optional[str] = None  # sales_invoice | purchase_invoice
    invoiceId: Optional[str] = None
    notes: Optional[str] = None
    paymentDate: datetime = Field(default_factory=datetime.utcnow)
    createdAt: datetime = Field(default_factory=datetime.utcnow)

    class Settings:
        name = "partypayments"


class ReturnItem(MongoModel):
    """One line the customer asked to send back."""

    productId: Optional[str] = None
    productName: str = ""
    image: Optional[str] = None
    color: str = ""
    size: str = ""
    variantSku: str = ""
    quantity: int = 1
    unitPrice: float = 0
    # Item value only — delivery is not refunded on a return.
    lineRefund: float = 0


class ReturnRequest(Document):
    """A customer's request to send items back, and its approval workflow.

    Distinct from `SalesReturn`, which is the accounting document posted once the
    goods are physically back. A ReturnRequest becomes a SalesReturn on receipt.
    """

    model_config = ConfigDict(populate_by_name=True, arbitrary_types_allowed=True, extra="ignore")

    number: str
    orderId: str
    orderNumber: Optional[str] = None
    customerId: Optional[str] = None
    customerName: Optional[str] = None
    items: list[ReturnItem] = Field(default_factory=list)
    reason: str = ""
    customerNote: str = ""
    # requested -> approved -> picked_up -> received, or rejected / cancelled
    status: str = "requested"
    refundAmount: float = 0
    rejectionReason: Optional[str] = None
    # Reverse pickup (always Delhivery) — absent when the pincode cannot be collected.
    carrier: Optional[str] = None
    awb: Optional[str] = None
    pickupServiceable: Optional[bool] = None
    pickupNote: Optional[str] = None
    salesReturnId: Optional[str] = None
    requestedAt: datetime = Field(default_factory=datetime.utcnow)
    approvedAt: Optional[datetime] = None
    rejectedAt: Optional[datetime] = None
    pickedUpAt: Optional[datetime] = None
    receivedAt: Optional[datetime] = None
    # Refund of refundAmount through Razorpay, only after receipt:
    # None -> processing -> refunded, or failed (retryable).
    refundStatus: Optional[str] = None
    refundedAmount: float = 0
    refundedAt: Optional[datetime] = None
    refundId: Optional[str] = None
    refundError: Optional[str] = None
    createdAt: datetime = Field(default_factory=datetime.utcnow)
    updatedAt: datetime = Field(default_factory=datetime.utcnow)

    class Settings:
        name = "return_requests"
        indexes = [
            IndexModel([("number", 1)], unique=True),
            IndexModel([("orderId", 1)]),
            IndexModel([("customerId", 1), ("createdAt", -1)]),
            IndexModel([("status", 1), ("createdAt", -1)]),
            IndexModel([("createdAt", -1)]),
        ]


class StockAlert(Document):
    """A shopper asking to hear when a sold-out size comes back."""

    model_config = ConfigDict(populate_by_name=True, arbitrary_types_allowed=True, extra="ignore")

    productId: str
    # "" when the whole product was sold out rather than one size.
    size: str = ""
    email: str
    customerId: Optional[str] = None
    # pending -> sent, or cancelled if the product disappears.
    status: str = "pending"
    createdAt: datetime = Field(default_factory=datetime.utcnow)
    notifiedAt: Optional[datetime] = None
    lastError: Optional[str] = None

    class Settings:
        name = "stock_alerts"
        indexes = [
            IndexModel([("productId", 1), ("size", 1), ("email", 1), ("status", 1)]),
            IndexModel([("status", 1), ("createdAt", 1)]),
        ]


class Review(Document):
    """A verified buyer's rating of a product. One per customer per product."""

    model_config = ConfigDict(populate_by_name=True, arbitrary_types_allowed=True, extra="ignore")

    productId: str
    customerId: str
    orderId: Optional[str] = None
    rating: int
    title: str = ""
    body: str = ""
    # Shown publicly: first name and last initial, never the full name or email.
    authorName: str = ""
    size: str = ""
    # published -> hidden by an admin, and back.
    status: str = "published"
    createdAt: datetime = Field(default_factory=datetime.utcnow)
    updatedAt: datetime = Field(default_factory=datetime.utcnow)

    class Settings:
        name = "reviews"
        indexes = [
            IndexModel([("productId", 1), ("customerId", 1)], unique=True),
            IndexModel([("productId", 1), ("status", 1), ("createdAt", -1)]),
            IndexModel([("status", 1), ("createdAt", -1)]),
        ]


class PincodeRoute(Document):
    """Destination pincode → carrier override.

    Seeded from DTDC's IP-dispatch branch list: pincodes DTDC will not deliver
    normally, which route to Delhivery instead. Anything absent here falls back
    to the default carrier.
    """

    model_config = ConfigDict(populate_by_name=True, arbitrary_types_allowed=True, extra="ignore")

    pincode: str
    carrier: str
    reason: str = ""
    # Which import produced this row, so a re-import can replace one cleanly.
    source: str = ""
    city: Optional[str] = None
    state: Optional[str] = None
    branch: Optional[str] = None
    tatDays: Optional[int] = None
    createdAt: datetime = Field(default_factory=datetime.utcnow)
    updatedAt: datetime = Field(default_factory=datetime.utcnow)

    class Settings:
        name = "pincode_routes"
        indexes = [
            IndexModel([("pincode", 1)], unique=True),
            IndexModel([("carrier", 1)]),
            IndexModel([("source", 1)]),
        ]


class Role(Document):
    name: Indexed(str, unique=True)  # type: ignore[valid-type]
    description: Optional[str] = None
    permissions: list[str] = Field(default_factory=list)
    isSystem: bool = False
    createdAt: datetime = Field(default_factory=datetime.utcnow)
    updatedAt: datetime = Field(default_factory=datetime.utcnow)

    class Settings:
        name = "roles"


class MediaAsset(Document):
    """Metadata for files in the media library (alt text, etc.)."""

    model_config = ConfigDict(populate_by_name=True, arbitrary_types_allowed=True, extra="ignore")

    key: Indexed(str, unique=True)  # type: ignore[valid-type]  # "{folder}/{name}"
    folder: str
    name: str
    altText: str = ""
    visible: bool = True
    url: Optional[str] = None
    createdAt: datetime = Field(default_factory=datetime.utcnow)
    updatedAt: datetime = Field(default_factory=datetime.utcnow)

    class Settings:
        name = "mediaassets"
        indexes = [IndexModel([("folder", 1), ("name", 1)])]


class WhatsAppMessage(Document):
    """One WhatsApp message, outbound (template we sent) or inbound (customer reply).

    ``dedupeKey`` is the send-once claim: ``abandoned:<checkoutId>``,
    ``order:<orderId>:<EVENT>``, ``campaign:<campaignId>:<phone>``. Insert first,
    and a duplicate-key error means it was already sent.
    """

    model_config = ConfigDict(populate_by_name=True, arbitrary_types_allowed=True, extra="ignore")

    direction: str = "out"  # out | in
    kind: str = "test"  # abandoned | order | campaign | test | inbound
    phone: str
    recipientName: Optional[str] = None
    wamid: Optional[str] = None
    dedupeKey: Optional[str] = None
    userId: Optional[Any] = None
    campaignId: Optional[Any] = None
    checkoutId: Optional[Any] = None
    orderId: Optional[Any] = None
    event: Optional[str] = None
    templateName: Optional[str] = None
    language: Optional[str] = None
    # queued → sent → delivered → read; failed and cancelled are terminal; received = inbound
    status: str = "queued"
    attempts: int = 0
    errorCode: Optional[int] = None
    errorTitle: Optional[str] = None
    text: Optional[str] = None
    sentAt: Optional[datetime] = None
    deliveredAt: Optional[datetime] = None
    readAt: Optional[datetime] = None
    failedAt: Optional[datetime] = None
    createdAt: datetime = Field(default_factory=datetime.utcnow)
    updatedAt: datetime = Field(default_factory=datetime.utcnow)

    class Settings:
        name = "whatsappmessages"
        indexes = [
            # Partial, not sparse: queued rows carry wamid=None and sparse still indexes nulls.
            IndexModel(
                [("wamid", 1)],
                name="wamid_1",
                unique=True,
                partialFilterExpression={"wamid": {"$type": "string"}},
            ),
            IndexModel(
                [("dedupeKey", 1)],
                name="dedupeKey_1",
                unique=True,
                partialFilterExpression={"dedupeKey": {"$type": "string"}},
            ),
            IndexModel([("campaignId", 1), ("status", 1)]),
            IndexModel([("phone", 1), ("createdAt", -1)]),
            IndexModel([("checkoutId", 1)], sparse=True),
            IndexModel([("orderId", 1)], sparse=True),
            IndexModel([("createdAt", -1)]),
        ]


class WhatsAppContact(Document):
    """Per-phone WhatsApp state, so guests without an account can opt out too."""

    phone: Indexed(str, unique=True)  # type: ignore[valid-type]  # digits with country code, e.g. 919876543210
    name: Optional[str] = None
    optedOut: bool = False
    optedOutAt: Optional[datetime] = None
    optOutSource: Optional[str] = None  # keyword | button | meta_131050 | admin
    lastInboundAt: Optional[datetime] = None
    lastInboundText: Optional[str] = None
    createdAt: datetime = Field(default_factory=datetime.utcnow)
    updatedAt: datetime = Field(default_factory=datetime.utcnow)

    class Settings:
        name = "whatsappcontacts"
        indexes = [IndexModel([("optedOut", 1)])]


class WhatsAppCampaign(Document):
    """A marketing template broadcast to a customer segment."""

    name: str
    templateName: str
    language: str = "en"
    # Body variables in order: {"source": "firstName" | "name" | "static", "value": "..."}
    params: list[dict] = Field(default_factory=list)
    headerMediaUrl: Optional[str] = None
    buttonParam: Optional[str] = None
    # {"segment": "all" | "ordered" | "never_ordered" | "ordered_within_days" | "inactive_days", "days": 30}
    audience: dict = Field(default_factory=lambda: {"segment": "all"})
    status: str = "draft"  # draft | scheduled | sending | completed | cancelled
    scheduledAt: Optional[datetime] = None
    pausedUntil: Optional[datetime] = None
    counts: dict = Field(default_factory=lambda: {"total": 0, "sent": 0, "delivered": 0, "read": 0, "failed": 0})
    createdBy: Optional[str] = None
    startedAt: Optional[datetime] = None
    completedAt: Optional[datetime] = None
    createdAt: datetime = Field(default_factory=datetime.utcnow)
    updatedAt: datetime = Field(default_factory=datetime.utcnow)

    class Settings:
        name = "whatsappcampaigns"
        indexes = [
            IndexModel([("status", 1), ("scheduledAt", 1)]),
            IndexModel([("createdAt", -1)]),
        ]


ALL_DOCUMENTS = [
    User,
    LoginOtp,
    AdminAccount,
    Product,
    Order,
    Category,
    Brand,
    Coupon,
    Warehouse,
    StockBalance,
    StockMovement,
    AbandonedCheckout,
    Setting,
    PaymentTransaction,
    TaxClass,
    Supplier,
    PurchaseOrder,
    GoodsReceipt,
    PurchaseInvoice,
    SalesInvoice,
    CreditNote,
    SalesReturn,
    PartyPayment,
    Role,
    MediaAsset,
    PincodeRoute,
    ReturnRequest,
    StockAlert,
    Review,
    WhatsAppMessage,
    WhatsAppContact,
    WhatsAppCampaign,
]
