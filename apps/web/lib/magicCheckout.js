/**
 * Razorpay Magic Checkout, shared by the product page (Buy now) and /checkout.
 *
 * start → POST /api/payments/magic/start (creates or reuses the pending order)
 * open  → Razorpay's one-click popup (phone, address, coupon, payment)
 * paid  → POST /api/payments/magic/verify, purchase event, then the caller redirects
 *
 * If verify fails or says "pending", confirmCheckoutPayment asks
 * /api/payments/status until Razorpay settles it; lib/pendingPayment.js keeps
 * the payment so it is picked up again if the tab reloads mid-payment.
 */
import { paymentService } from "@/api";
import { getAttributionSnapshot } from "@/lib/attribution";
import { clearCopiedCoupon, readCopiedCoupon } from "@/lib/copiedCoupon";
import { ensureGuestId, toMagicOrderItems } from "@/lib/magicOrderItems";
import {
  clearPendingPayment,
  rememberPendingPayment,
  unsettledPaymentMessage,
  waitForPayment,
} from "@/lib/pendingPayment";
import { stashPurchaseEvent, trackAddPaymentInfo } from "@/lib/tracking";
import { userErrorMessage } from "@/lib/userMessage";

export const RAZORPAY_STANDARD_SRC = "https://checkout.razorpay.com/v1/checkout.js";
// Magic Checkout ships its own build of Razorpay; a page loads only the one it needs.
export const RAZORPAY_MAGIC_SRC = "https://checkout.razorpay.com/v1/magic-checkout.js";

export function loadRazorpayScript(src = RAZORPAY_STANDARD_SRC) {
  if (typeof window !== "undefined" && window.Razorpay && document.querySelector(`script[src="${src}"]`)) {
    return Promise.resolve();
  }
  return new Promise((resolve, reject) => {
    const existing = document.querySelector(`script[src="${src}"]`);
    if (existing) {
      existing.addEventListener("load", () => resolve(), { once: true });
      existing.addEventListener("error", () => reject(new Error("Razorpay failed to load")), { once: true });
      return;
    }
    const script = document.createElement("script");
    script.src = src;
    script.async = true;
    script.onload = () => resolve();
    script.onerror = () => reject(new Error("Razorpay failed to load"));
    document.body.appendChild(script);
  });
}

/** Start loading the Magic script early (e.g. on hover of Buy now). Errors are ignored. */
export function prefetchMagicCheckout() {
  loadRazorpayScript(RAZORPAY_MAGIC_SRC).catch(() => {});
}

let configPromise = null;
/** { razorpayConfigured, magicCheckout } — fetched once per page load. */
export function getPaymentConfig() {
  if (!configPromise) {
    configPromise = paymentService.getConfig().catch((err) => {
      configPromise = null;
      throw err;
    });
  }
  return configPromise;
}

/** Create (or reuse) the pending order and its Razorpay order. Throws on failure. */
export async function startMagicCheckout({ items, localOrderId = null }) {
  await loadRazorpayScript(RAZORPAY_MAGIC_SRC);
  const paymentData = await paymentService.startMagicCheckout({
    localOrderId,
    orderItems: toMagicOrderItems(items),
    guestId: ensureGuestId(),
    attribution: getAttributionSnapshot(),
  });
  trackAddPaymentInfo(items, "razorpay_magic");
  return paymentData;
}

/**
 * Confirm a payment Razorpay reported as done: verify(), and when that throws
 * or says "pending", ask the server (which asks Razorpay) until it settles.
 * Resolves to { paid: true, order } or { paid: false, state, message }.
 * onConfirming() fires once if we have to wait.
 */
export async function confirmCheckoutPayment({ localOrderId, razorpayOrderId, verify, onConfirming }) {
  let verifyError = null;
  try {
    const verified = await verify();
    if (verified?.success) {
      clearPendingPayment({ localOrderId });
      return { paid: true, order: verified.order || {} };
    }
  } catch (err) {
    console.error("Verification failed:", err);
    verifyError = err;
  }
  onConfirming?.();
  const result = await waitForPayment(() =>
    paymentService.checkPaymentStatus({ localOrderId, razorpayOrderId })
  );
  if (result.state === "paid") {
    clearPendingPayment({ localOrderId });
    return { paid: true, order: result.order || {} };
  }
  if (result.state !== "pending") clearPendingPayment({ localOrderId });
  const fallback = unsettledPaymentMessage(result, localOrderId);
  const message =
    result.state === "unknown" && verifyError ? userErrorMessage(verifyError, fallback) : fallback;
  return { paid: false, state: result.state, message };
}

/**
 * Open the one-click popup for a started order.
 * onPaid(localOrderId) after the payment is confirmed; onError(message) for
 * failures; onDismiss() when the shopper closes the popup; onConfirming() when
 * Razorpay says paid but our confirmation is still on its way. `fallbackValue`
 * is the purchase value reported if the server doesn't return the paid total.
 * `source` ("cart" | "buyNow" | "product") says what to clear if the payment is
 * recovered after a reload (see PendingPaymentWatcher).
 */
export function openMagicCheckout({
  paymentData,
  items,
  fallbackValue = 0,
  source = "product",
  onPaid,
  onError,
  onDismiss,
  onConfirming,
}) {
  const localOrderId = paymentData.localOrderId;
  const rzOrderId = paymentData.razorpayOrderId || paymentData.razorpayOrder?.id;
  const keyId = paymentData.keyId;
  const amount = Number(paymentData.amount || paymentData.razorpayOrder?.amount || 0);
  if (!rzOrderId || !keyId || !Number.isFinite(amount) || amount < 100) {
    onError?.("Payment session is invalid. Please refresh and try again.");
    return;
  }
  const copiedCoupon = readCopiedCoupon();
  rememberPendingPayment({ localOrderId, razorpayOrderId: rzOrderId, source, items });

  const rzp = new window.Razorpay({
    key: keyId,
    amount,
    currency: paymentData.currency || "INR",
    name: "Urban Aana",
    description: `Order #${String(localOrderId).slice(-8)}`,
    order_id: rzOrderId,
    handler: async (response) => {
      const paidRzOrderId = response.razorpay_order_id || rzOrderId;
      const outcome = await confirmCheckoutPayment({
        localOrderId,
        razorpayOrderId: paidRzOrderId,
        onConfirming,
        verify: () =>
          paymentService.verifyMagicPayment({
            razorpayOrderId: paidRzOrderId,
            razorpayPaymentId: response.razorpay_payment_id,
            razorpaySignature: response.razorpay_signature,
            localOrderId,
          }),
      });
      if (!outcome.paid) {
        onError?.(outcome.message);
        return;
      }
      clearCopiedCoupon();
      // Delivery and the coupon are added in the popup, so the paid total
      // comes from the server.
      const paidOrder = outcome.order;
      stashPurchaseEvent({
        transactionId: localOrderId,
        value: Number(paidOrder.finalPrice) || fallbackValue,
        items,
        coupon: paidOrder.couponCode || "",
      });
      onPaid?.(localOrderId, { success: true, order: paidOrder });
    },
    prefill: {
      ...(paymentData.prefill || {}),
      // A code copied on a product page; Razorpay checks it with our apply-promotion endpoint.
      ...(copiedCoupon ? { coupon_code: copiedCoupon } : {}),
    },
    one_click_checkout: true,
    show_coupons: true,
    // Signed-in shoppers keep orders on their account's email.
    readonly: { email: Boolean(paymentData.prefill?.email) },
    theme: { color: "#DF1721" },
    modal: {
      // Stock is not released here: UPI apps close the modal while payment is
      // still completing. Unpaid holds lapse after STOCK_RESERVE_TTL_MINUTES
      // (12); a payment that lands later is held again or refunded.
      ondismiss: () => onDismiss?.(),
    },
  });
  rzp.on("payment.failed", (response) => {
    const err = response?.error || {};
    console.error("Razorpay payment.failed", err);
    onError?.(userErrorMessage(err.description || err.reason, "Payment didn’t go through. Please try another method."));
  });
  rzp.open();
}
