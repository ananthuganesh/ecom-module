"use client";

import { ChevronRightIcon } from "@/components/icons/storeIcons";
import { useState, useEffect } from "react";
import { orderService } from "@/api";
import { useAuthStore } from "@/store/useAuthStore";
import DashboardLayout from "@/components/dashboard/DashboardLayout";
import Link from "next/link";
import { motion } from "framer-motion";
import AccountOrderRow from "@/components/dashboard/AccountOrderRow";

function formatShippingAddress(addr) {
  if (!addr) return "";
  if (typeof addr === "string") return addr;
  return [
    addr.name,
    addr.house || addr.address || addr.address1 || addr.line1,
    addr.address2 || addr.line2,
    [addr.city, addr.state, addr.postalCode || addr.pincode]
      .filter(Boolean)
      .join(", "),
    addr.country,
  ]
    .filter(Boolean)
    .join("\n");
}

export default function DashboardOverview() {
  const { userInfo } = useAuthStore();
  const [orders, setOrders] = useState([]);
  const [loading, setLoading] = useState(true);
  const firstName = userInfo?.name?.split(" ")[0] || "there";

  useEffect(() => {
    const fetchDashboardData = async () => {
      try {
        const data = await orderService.getMyOrders();
        setOrders(Array.isArray(data) ? data : []);
      } catch (error) {
        console.error("Error fetching dashboard data:", error);
      } finally {
        setLoading(false);
      }
    };
    fetchDashboardData();
  }, []);

  const orderStatus = (o) =>
    String(o.orderStatus || o.status || "").toLowerCase();
  const stats = {
    totalOrders: orders.length,
    completedOrders: orders.filter((o) => orderStatus(o) === "delivered").length,
  };

  const savedAddresses = Array.isArray(userInfo?.addresses)
    ? userInfo.addresses
    : [];
  const shippingAddress =
    savedAddresses.find((a) => a.isDefault) ||
    savedAddresses[0] ||
    userInfo?.address ||
    null;
  const shippingAddressText = formatShippingAddress(shippingAddress);

  return (
    <DashboardLayout
      title={
        <>
          Welcome, <span className="title-knewave-accent">{firstName}</span>
        </>
      }
      eyebrow="Your account"
    >
      <div className="mb-8 grid grid-cols-2 gap-2 sm:gap-4">
        {[
          { label: "Total orders", value: stats.totalOrders },
          { label: "Delivered", value: stats.completedOrders },
        ].map((stat, idx) => (
          <motion.div
            key={stat.label}
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: idx * 0.06 }}
            className="rounded-xl border border-gray-200 bg-[#F8F8F8] p-3 sm:p-5"
          >
            <p className="text-xl font-semibold tracking-tight text-gray-900 sm:text-2xl">
              {stat.value}
            </p>
            <p className="mt-1 text-[11px] leading-tight text-gray-500 sm:text-[13px]">
              {stat.label}
            </p>
          </motion.div>
        ))}
      </div>

      <section className="mb-8 overflow-hidden rounded-xl border border-gray-200 bg-white">
        <div className="flex items-center justify-between border-b border-gray-200 px-5 py-4 sm:px-6">
          <h2 className="text-[16px] font-semibold text-gray-900">Recent orders</h2>
          <Link
            href="/account/orders"
            className="inline-flex items-center gap-1 text-[13px] font-medium text-[#DF1721] transition-colors hover:text-gray-900"
          >
            View all <ChevronRightIcon className="h-3.5 w-3.5" />
          </Link>
        </div>

        <div className="divide-y divide-gray-100">
          {loading ? (
            <div className="flex justify-center p-14">
              <div className="h-8 w-8 animate-spin rounded-full border-2 border-gray-300 border-t-gray-900" />
            </div>
          ) : orders.length === 0 ? (
            <div className="px-6 py-14 text-center">
              <p className="text-sm text-gray-500">No orders placed yet</p>
              <Link
                href="/collections/all"
                className="mt-5 inline-flex h-10 items-center justify-center rounded-lg bg-[#DF1721] px-6 text-sm font-medium text-white transition-colors hover:bg-[#B5121B]"
              >
                Shop the collection
              </Link>
            </div>
          ) : (
            orders.slice(0, 3).map((order) => (
              <AccountOrderRow key={order._id} order={order} />
            ))
          )}
        </div>
      </section>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 md:gap-5">
        <section className="rounded-xl border border-gray-200 bg-white p-5 sm:p-6">
          <h3 className="border-b border-gray-200 pb-3 text-[16px] font-semibold text-gray-900">
            Account information
          </h3>
          <div className="mt-5 space-y-4">
            <div>
              <p className="text-[12px] text-gray-500">Name</p>
              <p className="mt-0.5 text-sm font-medium text-gray-900">{userInfo?.name}</p>
            </div>
            <div>
              <p className="text-[12px] text-gray-500">Email</p>
              <p className="mt-0.5 text-sm font-medium text-gray-900">{userInfo?.email}</p>
            </div>
            <Link
              href="/account/settings"
              className="inline-block text-[13px] font-medium text-[#DF1721] transition-colors hover:text-gray-900"
            >
              Edit profile
            </Link>
          </div>
        </section>

        <section className="rounded-xl border border-gray-200 bg-[#F8F8F8] p-5 sm:p-6">
          <h3 className="border-b border-gray-200 pb-3 text-[16px] font-semibold text-gray-900">
            Shipping address
          </h3>
          {shippingAddressText ? (
            <div className="mt-5">
              <p className="whitespace-pre-line text-sm leading-relaxed text-gray-600">
                {shippingAddressText}
              </p>
              <Link
                href="/account/addresses"
                className="mt-4 inline-block text-[13px] font-medium text-[#DF1721] transition-colors hover:text-gray-900"
              >
                Manage addresses
              </Link>
            </div>
          ) : (
            <div className="mt-5">
              <p className="text-sm text-gray-500">No address saved yet.</p>
              <Link
                href="/account/addresses"
                className="mt-4 inline-flex h-10 items-center justify-center rounded-lg bg-[#DF1721] px-5 text-sm font-medium text-white transition-colors hover:bg-[#B5121B]"
              >
                Add address
              </Link>
            </div>
          )}
        </section>
      </div>
    </DashboardLayout>
  );
}
