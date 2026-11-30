"""Shared ERP helpers — line totals, numbering."""

from __future__ import annotations

from datetime import datetime

from app.documents import LineItem, Role, Setting, TaxClass
from app.services.gst import gst_rate_for_line, resolve_state_code, split_cgst_sgst_igst, taxable_and_tax
from app.services.variants import variant_sku


async def next_number(prefix: str, key: str) -> str:
    s = await Setting.find_one(Setting.key == key)
    n = 1
    if s and isinstance(s.value, dict):
        n = int(s.value.get("seq") or 0) + 1
        s.value = {**s.value, "seq": n}
        await s.save()
    else:
        await Setting(key=key, value={"seq": n}).insert()
    return f"{prefix}-{datetime.utcnow().strftime('%Y%m')}-{n:05d}"


SALES_INVOICE_START = 100000


async def next_sales_invoice_number() -> str:
    """Sales invoices: INV-100000, INV-100001, … (6 digits)."""
    key = "seq_sales_invoice"
    s = await Setting.find_one(Setting.key == key)
    if s and isinstance(s.value, dict):
        n = int(s.value.get("seq") or 0) + 1
        if n < SALES_INVOICE_START:
            n = SALES_INVOICE_START
        s.value = {**s.value, "seq": n, "format": "INV-6"}
        await s.save()
    else:
        n = SALES_INVOICE_START
        await Setting(key=key, value={"seq": n, "format": "INV-6"}).insert()
    return f"INV-{n:06d}"


def build_line(
    *,
    product_id: str | None,
    product_name: str,
    quantity: float,
    unit_price: float,
    tax_rate: float = 0,
    inclusive: bool = True,
    variant_sku: str = "",
    hsn_code: str | None = None,
    discount: float = 0,
) -> LineItem:
    """One invoice line. ``discount`` comes off the line value before GST is split out."""
    qty = float(quantity or 0)
    price = float(unit_price or 0)
    rate = float(tax_rate or 0)
    gross = qty * price
    line_discount = round(min(max(float(discount or 0), 0.0), gross), 2)
    line_amount = gross - line_discount
    taxable, tax = taxable_and_tax(line_amount, rate, inclusive=inclusive)
    return LineItem(
        productId=product_id,
        productName=product_name,
        variantSku=variant_sku or "",
        hsnCode=hsn_code,
        quantity=qty,
        unitPrice=price,
        discountAmount=line_discount,
        taxRate=rate,
        taxableAmount=taxable,
        taxAmount=tax,
        totalAmount=round(taxable + tax, 2) if not inclusive else round(line_amount, 2),
    )


def allocate_order_discount(order) -> list[float]:
    """Spread the order-level coupon across item lines by value, to the paise.

    Rounding drift lands on the last priced line so the shares sum exactly to
    the discount (capped at the item total). Mirrors returns._line_refund.
    """
    lines = list(getattr(order, "items", None) or [])
    # Orders priced by the discount resolver carry each line's exact share
    # (a product discount belongs to its own items, not the whole cart).
    details = getattr(order, "transactionDetails", None) or {}
    exact = details.get("lineDiscounts") if isinstance(details, dict) else None
    total = float(getattr(order, "discountAmount", 0) or getattr(order, "discount", 0) or 0)
    if (
        isinstance(exact, list)
        and len(exact) == len(lines)
        and total > 0
        and abs(sum(float(x or 0) for x in exact) - total) < 0.011
    ):
        shares = [round(max(0.0, float(x or 0)), 2) for x in exact]
        drift = round(total - sum(shares), 2)
        if drift and shares:
            last = max(i for i, v in enumerate(shares) if v > 0) if any(shares) else len(shares) - 1
            shares[last] = round(shares[last] + drift, 2)
        return shares
    values = [
        float(getattr(line, "price", 0) or 0) * float(getattr(line, "quantity", 0) or 0)
        for line in lines
    ]
    gross = sum(values)
    discount = float(getattr(order, "discountAmount", 0) or getattr(order, "discount", 0) or 0)
    discount = round(min(max(discount, 0.0), gross), 2)
    shares = [0.0] * len(lines)
    if gross <= 0 or discount <= 0:
        return shares

    last = max(i for i, v in enumerate(values) if v > 0)
    allocated = 0.0
    for i, value in enumerate(values):
        if i == last:
            break
        shares[i] = round(discount * value / gross, 2)
        allocated += shares[i]
    shares[last] = round(discount - allocated, 2)
    return shares


def summarize_lines(items: list[LineItem], seller_state: str, buyer_state: str) -> dict:
    subtotal = round(sum(i.taxableAmount for i in items), 2)
    tax_total = round(sum(i.taxAmount for i in items), 2)
    split = split_cgst_sgst_igst(tax_total, seller_state, buyer_state)
    grand = round(subtotal + tax_total, 2)
    return {
        "subtotal": subtotal,
        "taxTotal": tax_total,
        "cgst": split["cgst"],
        "sgst": split["sgst"],
        "igst": split["igst"],
        "grandTotal": grand,
    }


async def get_tax_rate(tax_class_id: str | None) -> float:
    from bson import ObjectId

    if tax_class_id and ObjectId.is_valid(tax_class_id):
        tc = await TaxClass.get(ObjectId(tax_class_id))
        if tc and float(tc.rate or 0) > 0:
            return float(tc.rate)

    # Fall back to store default tax class (e.g. GST 5%)
    default = await TaxClass.find_one(TaxClass.isDefault == True, TaxClass.isActive == True)  # noqa: E712
    if default and float(default.rate or 0) > 0:
        return float(default.rate)

    active = await TaxClass.find_one(TaxClass.isActive == True)  # noqa: E712
    if active and float(active.rate or 0) > 0:
        return float(active.rate)

    return 0.0


DEFAULT_ROLES = [
    {
        "name": "Admin",
        "description": "Full access",
        "isSystem": True,
        "permissions": ["*"],
    },
    {
        "name": "Staff",
        "description": "Store operations without user management",
        "isSystem": True,
        "permissions": [
            "admin.access",
            "orders.read",
            "orders.write",
            "invoices.read",
            "invoices.write",
            "customers.read",
            "customers.write",
            "stock.read",
            "stock.write",
            "payments.read",
            "payments.write",
            "reports.read",
            "analytics.read",
            "marketing.read",
            "marketing.write",
        ],
    },
]


ACTIVE_ROLE_NAMES = {row["name"] for row in DEFAULT_ROLES}


async def ensure_default_roles() -> list[Role]:
    """Keep only Admin + Staff. Deletes every other role document."""
    from app.documents import AdminAccount, User

    existing = await Role.find_all().to_list()
    by_name = {r.name: r for r in existing}

    # Purge anything that is not Admin or Staff.
    for role in existing:
        if role.name in ACTIVE_ROLE_NAMES:
            continue
        role_id = str(role.id)
        accounts = await AdminAccount.find(AdminAccount.roleId == role_id).to_list()
        for account in accounts:
            account.roleId = None
            account.updatedAt = datetime.utcnow()
            await account.save()
        # Legacy: clear stale roleIds left on customer docs
        users = await User.find(User.roleId == role_id).to_list()
        for user in users:
            user.roleId = None
            user.updatedAt = datetime.utcnow()
            await user.save()
        await role.delete()
        by_name.pop(role.name, None)

    # Ensure Admin + Staff exist and stay in sync.
    for row in DEFAULT_ROLES:
        role = by_name.get(row["name"])
        if not role:
            role = Role(**row)
            await role.insert()
            by_name[role.name] = role
            continue
        current = list(role.permissions or [])
        if role.name != "Admin":
            current = [p for p in current if p != "*"]
        merged = list(dict.fromkeys([*current, *row["permissions"]]))
        if role.name == "Admin":
            merged = ["*"]
        changed = (
            merged != list(role.permissions or [])
            or role.description != row["description"]
            or not role.isSystem
        )
        if changed:
            role.permissions = merged
            role.description = row["description"]
            role.isSystem = True
            role.updatedAt = datetime.utcnow()
            await role.save()

    admin_role = by_name.get("Admin")
    staff_role = by_name.get("Staff")
    active_ids = {str(r.id) for r in (admin_role, staff_role) if r}

    # Keep AdminAccount roleIds healthy.
    tagged = await AdminAccount.find_all().to_list()
    for account in tagged:
        rid = str(account.roleId or "").strip()
        if account.isAdmin:
            if admin_role and rid != str(admin_role.id):
                account.roleId = str(admin_role.id)
                account.updatedAt = datetime.utcnow()
                await account.save()
            continue
        if rid and rid not in active_ids:
            account.roleId = None
            account.updatedAt = datetime.utcnow()
            await account.save()

    return [by_name[name] for name in ("Admin", "Staff") if name in by_name]


async def company_profile() -> dict:
    s = await Setting.find_one(Setting.key == "company_profile")
    return dict(s.value) if s and isinstance(s.value, dict) else {}


def gst_enabled(company: dict | None = None) -> bool:
    profile = company or {}
    return bool(str(profile.get("gstin") or "").strip())


async def ensure_order_invoice(order, *, actor=None):
    """
    Every order gets an invoice.
    GST lines (CGST/SGST/IGST) only when store GSTIN is set in Settings → General.
    """
    from bson import ObjectId

    from app.documents import Order, Product, SalesInvoice, User

    if getattr(order, "invoiceId", None):
        existing = await SalesInvoice.get(ObjectId(order.invoiceId)) if ObjectId.is_valid(str(order.invoiceId)) else None
        if existing:
            return existing

    existing = await SalesInvoice.find_one(SalesInvoice.orderId == str(order.id))
    if existing:
        if not order.invoiceId:
            order.invoiceId = str(existing.id)
            order.invoiceNumber = existing.number
            await order.save()
        return existing

    company = await company_profile()
    use_gst = gst_enabled(company)
    seller_state = resolve_state_code(company.get("stateCode"), company.get("stateName"))

    customer_id = str(order.customerId) if order.customerId else None
    customer_name = None
    customer_gstin = None
    user = None
    if customer_id and ObjectId.is_valid(customer_id):
        user = await User.get(ObjectId(customer_id))
        if user:
            customer_name = user.name
            customer_gstin = getattr(user, "gstin", None)

    addr = order.shippingAddress or {}
    customer_state = invoice_buyer_state(order, user)
    if not customer_name:
        customer_name = addr.get("name") or addr.get("fullName") or None
    if not customer_gstin:
        customer_gstin = addr.get("gstin") or addr.get("GSTIN") or None

    items: list[LineItem] = []
    discount_shares = allocate_order_discount(order)
    for idx, oi in enumerate(order.items or []):
        product = None
        if oi.productId:
            try:
                pid = oi.productId if isinstance(oi.productId, ObjectId) else ObjectId(str(oi.productId))
                product = await Product.get(pid)
            except Exception:
                product = None

        if use_gst:
            # Apparel slab from the sale value per piece after the coupon share
            # (≤ ₹2,500 → 5%), never from MRP.
            sale_value = float(oi.price or 0) * float(oi.quantity or 0) - discount_shares[idx]
            rate = gst_rate_for_line(sale_value, oi.quantity)
            inclusive = (product.priceTaxMode if product else "inclusive") != "exclusive"
        else:
            rate = 0.0
            inclusive = True

        sku = ""
        if product:
            sku = variant_sku(
                product,
                color=getattr(oi, "color", None) or "",
                size=getattr(oi, "size", None) or "",
            )

        items.append(
            build_line(
                product_id=str(product.id) if product else (str(oi.productId) if oi.productId else None),
                product_name=(product.productName if product else "Item"),
                quantity=oi.quantity,
                unit_price=oi.price,
                tax_rate=rate,
                inclusive=inclusive,
                variant_sku=sku,
                hsn_code=product.hsnCode if product else None,
                discount=discount_shares[idx],
            )
        )

    if not items:
        return None

    totals = summarize_lines(items, seller_state, customer_state)
    amount_paid = 0.0
    status = "open"
    if order.paymentStatus == "paid":
        amount_paid = totals["grandTotal"]
        status = "paid"

    doc = SalesInvoice(
        number=await next_sales_invoice_number(),
        orderId=str(order.id),
        customerId=customer_id,
        customerName=customer_name,
        customerGstin=customer_gstin,
        customerStateCode=customer_state,
        sellerStateCode=seller_state,
        items=items,
        amountPaid=amount_paid,
        balanceDue=round(totals["grandTotal"] - amount_paid, 2),
        status=status if amount_paid < totals["grandTotal"] else "paid",
        isGstInvoice=use_gst,
        couponCode=(order.couponCode or None) if any(discount_shares) else None,
        **totals,
    )
    await doc.insert()

    order.invoiceId = str(doc.id)
    order.invoiceNumber = doc.number
    await order.save()

    return doc


def invoice_buyer_state(order, user=None) -> str:
    """Place-of-supply state code: the customer's profile state, else the delivery address."""
    addr = order.shippingAddress or {}
    return resolve_state_code(
        getattr(user, "stateCode", None) if user else None,
        getattr(user, "stateName", None) if user else None,
        addr.get("stateCode"),
        addr.get("state"),
        addr.get("stateName"),
    )


async def refresh_invoice_place_of_supply(order) -> bool:
    """Redo the CGST+SGST / IGST split after the delivery state changed.

    Line amounts and the grand total don't depend on the state, so the same
    invoice (and number) is kept; only the buyer state and the split move.
    Returns True when the invoice was updated.
    """
    from bson import ObjectId

    from app.documents import SalesInvoice, User

    inv = None
    if getattr(order, "invoiceId", None) and ObjectId.is_valid(str(order.invoiceId)):
        inv = await SalesInvoice.get(ObjectId(order.invoiceId))
    if inv is None:
        inv = await SalesInvoice.find_one(SalesInvoice.orderId == str(order.id))
    if inv is None or inv.status == "void":
        return False

    user = None
    if order.customerId and ObjectId.is_valid(str(order.customerId)):
        user = await User.get(ObjectId(str(order.customerId)))
    buyer = invoice_buyer_state(order, user)
    if buyer == (inv.customerStateCode or ""):
        return False

    seller = inv.sellerStateCode
    if not seller:
        company = await company_profile()
        seller = resolve_state_code(company.get("stateCode"), company.get("stateName"))
    totals = summarize_lines(list(inv.items or []), seller, buyer)
    previous = inv.customerStateCode or "unknown"
    inv.customerStateCode = buyer
    inv.cgst, inv.sgst, inv.igst = totals["cgst"], totals["sgst"], totals["igst"]
    stamp = datetime.utcnow().strftime("%Y-%m-%d")
    note = f"Place of supply changed {previous} → {buyer or 'unknown'} on {stamp} (delivery address updated)."
    inv.notes = f"{inv.notes}\n{note}" if inv.notes else note
    await inv.save()
    return True


async def ensure_order_invoice_safe(order, *, actor=None, context: str = "") -> None:
    """Best-effort invoice create — never blocks order/payment/fulfillment flows."""
    try:
        await ensure_order_invoice(order, actor=actor)
    except Exception as exc:
        label = f" ({context})" if context else ""
        print(f"[Invoice] auto-create failed{label}: {exc}")


_FULFILLMENT_ORDER_STATUSES = {
    "processing",
    "shipped",
    "out for delivery",
    "delivered",
}


def is_fulfillment_status(status: str | None = None, shipping_status: str | None = None) -> bool:
    s = str(status or "").strip().lower()
    ship = str(shipping_status or "").strip().lower()
    if s in _FULFILLMENT_ORDER_STATUSES:
        return True
    tokens = ("ship", "transit", "deliver", "ready", "awaiting", "out for", "fulfill")
    return any(t in ship for t in tokens)


async def ensure_invoice_on_fulfillment(order, *, actor=None, context: str = "fulfillment") -> None:
    """Create invoice when an order moves into fulfillment (shipped / delivered / etc.)."""
    if is_fulfillment_status(getattr(order, "status", None), getattr(order, "shippingStatus", None)):
        await ensure_order_invoice_safe(order, actor=actor, context=context)
