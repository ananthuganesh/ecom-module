import { describe, it } from "node:test";
import assert from "node:assert/strict";
import {
  PENDING_PAYMENT_MAX_AGE_MS,
  clearPendingPayment,
  readPendingPayment,
  rememberPendingPayment,
  unsettledPaymentMessage,
  waitForPayment,
} from "./pendingPayment.js";

function memoryStorage() {
  const data = new Map();
  return {
    getItem: (k) => (data.has(k) ? data.get(k) : null),
    setItem: (k, v) => data.set(k, String(v)),
    removeItem: (k) => data.delete(k),
  };
}

const noSleep = async () => {};

describe("pending payment record", () => {
  it("remembers the order, the Razorpay order and the cart lines to clear", () => {
    const storage = memoryStorage();
    rememberPendingPayment(
      {
        localOrderId: "o1",
        razorpayOrderId: "order_A",
        source: "cart",
        items: [{ _id: "p1", size: "M", color: "", name: "Tee", price: 999 }],
      },
      { storage, now: 1000 }
    );
    assert.deepEqual(readPendingPayment({ storage, now: 2000 }), {
      localOrderId: "o1",
      razorpayOrderId: "order_A",
      source: "cart",
      items: [{ _id: "p1", size: "M", color: "" }],
      at: 1000,
    });
  });

  it("forgets it after an hour", () => {
    const storage = memoryStorage();
    rememberPendingPayment({ localOrderId: "o1", razorpayOrderId: "order_A" }, { storage, now: 0 });
    assert.equal(readPendingPayment({ storage, now: PENDING_PAYMENT_MAX_AGE_MS }), null);
    assert.equal(storage.getItem("ua_pending_payment"), null);
  });

  it("clears only the named order's record", () => {
    const storage = memoryStorage();
    rememberPendingPayment({ localOrderId: "o2", razorpayOrderId: "order_B" }, { storage, now: 0 });
    clearPendingPayment({ storage, localOrderId: "o1" });
    assert.equal(readPendingPayment({ storage, now: 1 }).localOrderId, "o2");
    clearPendingPayment({ storage, localOrderId: "o2" });
    assert.equal(readPendingPayment({ storage, now: 1 }), null);
  });

  it("ignores junk and missing ids", () => {
    const storage = memoryStorage();
    storage.setItem("ua_pending_payment", "{not json");
    assert.equal(readPendingPayment({ storage }), null);
    rememberPendingPayment({ localOrderId: "o1" }, { storage });
    assert.equal(readPendingPayment({ storage }), null);
    assert.equal(readPendingPayment({ storage: null }), null);
  });
});

describe("waitForPayment", () => {
  it("keeps asking while pending and returns the settled reply", async () => {
    const replies = [{ state: "pending" }, { state: "pending" }, { state: "paid", order: { _id: "o1" } }];
    let calls = 0;
    const result = await waitForPayment(async () => replies[calls++], { sleep: noSleep });
    assert.equal(result.state, "paid");
    assert.equal(calls, 3);
  });

  it("retries network errors and gives up as pending after the last attempt", async () => {
    let calls = 0;
    const result = await waitForPayment(
      async () => {
        calls += 1;
        if (calls === 1) throw new Error("Network Error");
        return { state: "pending" };
      },
      { attempts: 4, sleep: noSleep }
    );
    assert.deepEqual(result, { state: "pending" });
    assert.equal(calls, 4);
  });

  it("stops at once for a payment the server doesn't know", async () => {
    let calls = 0;
    const result = await waitForPayment(
      async () => {
        calls += 1;
        throw { response: { status: 404 } };
      },
      { sleep: noSleep }
    );
    assert.deepEqual(result, { state: "unknown" });
    assert.equal(calls, 1);
  });
});

describe("unsettledPaymentMessage", () => {
  it("uses the server's reason for refunds and failures", () => {
    const msg = "The item sold out before your payment came through, so your payment has been refunded.";
    assert.equal(unsettledPaymentMessage({ state: "refunded", message: msg }, "o1"), msg);
  });

  it("tells a still-pending shopper not to pay again, with the order id", () => {
    const msg = unsettledPaymentMessage({ state: "pending" }, "abc123");
    assert.match(msg, /don’t pay again/);
    assert.match(msg, /abc123/);
  });
});
