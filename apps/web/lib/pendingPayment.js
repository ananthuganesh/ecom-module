/**
 * A Razorpay payment that has been opened but not yet confirmed on our side.
 *
 * Kept in localStorage so the outcome isn't lost when Razorpay's handler never
 * runs (mobile browsers often reload the tab during a UPI app switch) or when
 * the verify call fails. The site asks POST /api/payments/status about it and
 * moves on to the success page once the order is paid.
 */

export const PENDING_PAYMENT_KEY = "ua_pending_payment";
// Past this, an unpaid checkout has long been released; stop asking about it.
export const PENDING_PAYMENT_MAX_AGE_MS = 60 * 60 * 1000;

function browserStorage() {
  try {
    return typeof window === "undefined" ? null : window.localStorage;
  } catch {
    return null;
  }
}

/**
 * source: "cart" | "buyNow" | "product" — what to clear once it is paid.
 * items: cart lines ({ _id, size, color }) to remove from the cart.
 */
export function rememberPendingPayment(
  { localOrderId, razorpayOrderId, source = "", items = [] },
  { storage = browserStorage(), now = Date.now() } = {}
) {
  if (!storage || !localOrderId || !razorpayOrderId) return;
  const record = {
    localOrderId: String(localOrderId),
    razorpayOrderId: String(razorpayOrderId),
    source,
    items: (items || []).map((i) => ({ _id: i._id, size: i.size || "", color: i.color || "" })),
    at: now,
  };
  try {
    storage.setItem(PENDING_PAYMENT_KEY, JSON.stringify(record));
  } catch {
    /* storage full or blocked: recovery just won't survive a reload */
  }
}

export function readPendingPayment({ storage = browserStorage(), now = Date.now() } = {}) {
  if (!storage) return null;
  let record = null;
  try {
    record = JSON.parse(storage.getItem(PENDING_PAYMENT_KEY) || "null");
  } catch {
    record = null;
  }
  if (!record || !record.localOrderId || !record.razorpayOrderId) return null;
  if (!(now - Number(record.at || 0) < PENDING_PAYMENT_MAX_AGE_MS)) {
    clearPendingPayment({ storage });
    return null;
  }
  return record;
}

/** Clear the record; with localOrderId, only if it is that order's. */
export function clearPendingPayment({ storage = browserStorage(), localOrderId = null } = {}) {
  if (!storage) return;
  try {
    if (localOrderId) {
      const record = JSON.parse(storage.getItem(PENDING_PAYMENT_KEY) || "null");
      if (record && String(record.localOrderId) !== String(localOrderId)) return;
    }
    storage.removeItem(PENDING_PAYMENT_KEY);
  } catch {
    /* ignore */
  }
}

const defaultSleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/**
 * Ask checkStatus() until the payment is settled either way.
 * Resolves to the status reply ({ state: "paid" | "refunded" | "failed", … }),
 * { state: "pending" } when it is still open after every attempt, or
 * { state: "unknown" } when the server doesn't know this payment.
 */
export async function waitForPayment(checkStatus, { attempts = 20, intervalMs = 3000, sleep = defaultSleep } = {}) {
  for (let i = 0; i < attempts; i += 1) {
    if (i > 0) await sleep(intervalMs);
    try {
      const reply = await checkStatus();
      if (reply && reply.state && reply.state !== "pending") return reply;
    } catch (err) {
      const status = err?.response?.status;
      // 400/404: not a payment we can look up. Anything else (network, 5xx, 429) is worth another try.
      if (status === 400 || status === 404) return { state: "unknown" };
    }
  }
  return { state: "pending" };
}

/** What to tell the shopper when the payment isn't confirmed as paid. */
export function unsettledPaymentMessage(result, localOrderId) {
  if (result?.message && (result.state === "refunded" || result.state === "failed")) {
    return result.message;
  }
  return (
    "We’re still confirming your payment. If money was deducted, please don’t pay again: " +
    "your order will confirm automatically, or the amount will be refunded. " +
    `Need help? Contact us with Order ID ${localOrderId}.`
  );
}
