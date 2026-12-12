import client from "../../axios/client.js";
import { userEndpoints } from "../../endpoints/user.js";

const { razorpay: e, orders: o } = userEndpoints;

/**
 * Service to handle Razorpay payment flows
 */
export const paymentService = {
  getConfig: () => client.get(e.config).then((res) => res.data),

  /**
   * Step 1: Create a Razorpay order from a local localOrderId
   * @param {string} localOrderId
   * @returns {Promise<{razorpayOrder: Object, keyId: string}>}
   */
  createRazorpayOrder: (localOrderId) =>
    client.post(e.createOrder, { localOrderId }).then((res) => res.data),

  /**
   * Step 2: Verify the payment signature after checkout is complete
   * @param {Object} verificationData - { razorpayOrderId, razorpayPaymentId, razorpaySignature, localOrderId }
   * @returns {Promise<Object>} The updated order
   */
  verifyPayment: (verificationData) =>
    client.post(e.verify, verificationData).then((res) => res.data),

  /**
   * Magic Checkout (one-click): create the order and its Razorpay order, signed
   * in or not. Pass the previous localOrderId to reuse it when reopening.
   */
  startMagicCheckout: (data) => client.post(e.magicStart, data).then((res) => res.data),

  /** Confirm a Magic Checkout payment by Razorpay's signature (no login needed). */
  verifyMagicPayment: (data) => client.post(e.magicVerify, data).then((res) => res.data),

  /**
   * Where a payment stands, asked of Razorpay by the server (no login needed).
   * Settles a captured payment the webhook hasn't. { localOrderId, razorpayOrderId }
   * → { state: "paid" | "pending" | "refunded" | "failed", message?, order }
   */
  checkPaymentStatus: (data) => client.post(e.status, data).then((res) => res.data),

  /**
   * Record Razorpay modal dismiss. Does not drop the stock hold (UPI can
   * still capture after the modal closes). Unpaid holds expire via TTL.
   */
  releaseReservation: (localOrderId) =>
    client
      .post(o.releaseReservation(localOrderId))
      .then((res) => res.data)
      .catch(() => null),
};

export default paymentService;
