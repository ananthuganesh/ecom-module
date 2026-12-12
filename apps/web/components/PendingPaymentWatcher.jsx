"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { usePathname, useRouter } from "next/navigation";

import { paymentService } from "@/api";
import {
  clearPendingPayment,
  readPendingPayment,
  waitForPayment,
} from "@/lib/pendingPayment";
import { useBuyNowStore } from "@/store/useBuyNowStore";
import { useCartStore } from "@/store/useCartStore";

// A fresh payment may still be capturing; ask a few times before leaving it.
const FRESH_MS = 15 * 60 * 1000;

/**
 * Picks up a payment whose confirmation the page lost: mobile browsers often
 * reload the tab while the shopper is in their UPI app, so Razorpay's handler
 * never runs. On load and whenever the tab comes back into view, asks the
 * server about the remembered payment; paid → success page, refunded → says so.
 */
export default function PendingPaymentWatcher() {
  const pathname = usePathname() || "";
  const router = useRouter();
  const [notice, setNotice] = useState("");
  const checking = useRef(false);
  const skip = pathname.startsWith("/admin") || pathname.startsWith("/checkout/success");

  const check = useCallback(async () => {
    if (skip || checking.current) return;
    const record = readPendingPayment();
    if (!record) return;
    checking.current = true;
    try {
      const age = Date.now() - Number(record.at || 0);
      const result = await waitForPayment(
        () =>
          paymentService.checkPaymentStatus({
            localOrderId: record.localOrderId,
            razorpayOrderId: record.razorpayOrderId,
          }),
        { attempts: age < FRESH_MS ? 4 : 1 }
      );
      if (result.state === "pending") return;
      clearPendingPayment({ localOrderId: record.localOrderId });
      if (result.state === "paid") {
        if (record.source === "cart") useCartStore.getState().removeItems(record.items || []);
        if (record.source === "buyNow") useBuyNowStore.getState().clearBuyNow();
        router.push(`/checkout/success?orderId=${record.localOrderId}`);
      } else if (result.message) {
        setNotice(result.message);
      }
    } finally {
      checking.current = false;
    }
  }, [skip, router]);

  useEffect(() => {
    if (skip) return undefined;
    check();
    const onVisible = () => {
      if (document.visibilityState === "visible") check();
    };
    document.addEventListener("visibilitychange", onVisible);
    window.addEventListener("pageshow", onVisible);
    return () => {
      document.removeEventListener("visibilitychange", onVisible);
      window.removeEventListener("pageshow", onVisible);
    };
  }, [skip, check]);

  if (!notice) return null;
  return (
    <div
      role="status"
      className="fixed inset-x-3 bottom-3 z-[250] mx-auto flex max-w-md items-start gap-3 rounded-lg border border-gray-200 bg-white p-4 text-sm text-gray-800 shadow-lg"
    >
      <p className="flex-1 leading-relaxed">{notice}</p>
      <button
        type="button"
        onClick={() => setNotice("")}
        className="shrink-0 rounded px-2 py-1 text-[13px] font-semibold text-gray-600 hover:bg-gray-100 hover:text-gray-900"
      >
        Dismiss
      </button>
    </div>
  );
}

