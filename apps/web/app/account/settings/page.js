"use client";

import { Mail, Pencil, Phone, Plus } from "@/components/icons";
import { useMemo, useState } from "react";
import { authService } from "@/api";
import { useAuthStore } from "@/store/useAuthStore";
import DashboardLayout from "@/components/dashboard/DashboardLayout";
import { userErrorMessage } from "@/lib/userMessage";
import { motion } from "framer-motion";

const LABEL = "mb-1.5 block text-[13px] font-medium text-gray-700";
const INPUT =
  "h-10 w-full rounded-md border border-gray-300 bg-white px-3 text-[14px] text-gray-900 placeholder:text-gray-400 focus:border-[#222222] focus:outline-none focus:ring-1 focus:ring-[#222222]";
const ROW = "border-b border-gray-100 py-4 first:pt-0 last:border-0 last:pb-0";
const PRIMARY_BTN =
  "inline-flex h-10 items-center justify-center rounded-lg bg-[#DF1721] px-5 text-sm font-medium text-white transition-colors hover:bg-[#B5121B] disabled:opacity-50";
const SECONDARY_BTN =
  "inline-flex h-10 items-center justify-center gap-1.5 rounded-lg border border-gray-200 bg-white px-4 text-sm font-medium text-gray-800 transition-colors hover:bg-gray-50 disabled:opacity-50";

/** A read-only field: label, value, optional hint, and an optional Edit/Add button. */
function FieldRow({ label, value, hint, actionLabel, onAction, icon: Icon = Pencil }) {
  return (
    <div className={`${ROW} flex items-start justify-between gap-4`}>
      <div className="min-w-0">
        <p className={LABEL}>{label}</p>
        <p className="truncate text-[14px] text-gray-900">{value || "—"}</p>
        {hint ? <p className="mt-1.5 text-[12px] text-gray-500">{hint}</p> : null}
      </div>
      {onAction ? (
        <button type="button" onClick={onAction} className={`${SECONDARY_BTN} shrink-0`}>
          <Icon className="h-3.5 w-3.5" />
          {actionLabel}
        </button>
      ) : null}
    </div>
  );
}

const AVATAR_COLORS = [
  "#DF1721",
  "#1F4B99",
  "#0F766E",
  "#B45309",
  "#7C3AED",
  "#BE185D",
  "#166534",
  "#1E3A5F",
  "#9A3412",
  "#334155",
];

function avatarColorFor(seed) {
  const text = String(seed || "U");
  let hash = 0;
  for (let i = 0; i < text.length; i += 1) {
    hash = (hash * 31 + text.charCodeAt(i)) >>> 0;
  }
  return AVATAR_COLORS[hash % AVATAR_COLORS.length];
}

function nameInitial(name) {
  const letter = String(name || "").trim().charAt(0);
  return letter ? letter.toUpperCase() : "?";
}

function toIndianMobile(value) {
  let digits = String(value || "").replace(/\D/g, "");
  if (digits.startsWith("91") && digits.length >= 12) {
    digits = digits.slice(-10);
  } else if (digits.startsWith("0") && digits.length === 11) {
    digits = digits.slice(1);
  }
  return digits.slice(0, 10);
}

const isIndianMobile = (phone) => /^[6-9]\d{9}$/.test(String(phone || ""));

export default function SettingsPage() {
  const { userInfo, setUserInfo } = useAuthStore();
  const lockedPhone = toIndianMobile(userInfo?.phone);
  const phoneLocked = Boolean(lockedPhone);
  const [updating, setUpdating] = useState(false);
  const [message, setMessage] = useState({ type: "", text: "" });
  // Which field is open for editing ("name" | "phone" | null) and its draft value.
  const [editing, setEditing] = useState(null);
  const [draft, setDraft] = useState("");

  const startEdit = (field) => {
    setMessage({ type: "", text: "" });
    setDraft(field === "name" ? userInfo?.name || "" : "");
    setEditing(field);
  };

  const cancelEdit = () => {
    setEditing(null);
    setDraft("");
  };

  const handleSave = async (e) => {
    e.preventDefault();
    const payload = {};
    if (editing === "name") {
      const name = draft.trim();
      if (!name) {
        setMessage({ type: "error", text: "Enter your full name." });
        return;
      }
      if (name === (userInfo?.name || "")) {
        cancelEdit();
        return;
      }
      payload.name = name;
    } else if (editing === "phone") {
      const phone = toIndianMobile(draft);
      if (!isIndianMobile(phone)) {
        setMessage({ type: "error", text: "Enter a valid 10-digit Indian mobile number." });
        return;
      }
      payload.phone = phone;
    } else {
      return;
    }

    setUpdating(true);
    setMessage({ type: "", text: "" });
    try {
      const data = await authService.updateProfile(payload);
      setUserInfo(data);
      setMessage({
        type: "success",
        text: payload.name ? "Name updated." : "Phone number added.",
      });
      cancelEdit();
    } catch (error) {
      setMessage({
        type: "error",
        text: userErrorMessage(error, "We couldn’t update your profile. Please try again."),
      });
    } finally {
      setUpdating(false);
    }
  };

  const editForm = (field, label, input, hint) => (
    <form onSubmit={handleSave} className={ROW}>
      <label htmlFor={`settings-${field}`} className={LABEL}>
        {label}
      </label>
      {input}
      {hint ? <p className="mt-1.5 text-[12px] text-gray-500">{hint}</p> : null}
      <div className="mt-3 flex gap-2">
        <button type="submit" disabled={updating} className={PRIMARY_BTN}>
          {updating ? (
            <span className="h-4 w-4 animate-spin rounded-full border-2 border-white/30 border-t-white" />
          ) : (
            "Save"
          )}
        </button>
        <button type="button" onClick={cancelEdit} disabled={updating} className={SECONDARY_BTN}>
          Cancel
        </button>
      </div>
    </form>
  );

  const displayName = (editing === "name" ? draft : "") || userInfo?.name || "";
  const initial = useMemo(() => nameInitial(displayName), [displayName]);
  const avatarBg = useMemo(
    () => avatarColorFor(userInfo?.email || userInfo?._id || displayName),
    [userInfo?.email, userInfo?._id, displayName]
  );

  return (
    <DashboardLayout
      title={
        <>
          Account <span className="title-knewave-accent">Settings</span>
        </>
      }
      eyebrow="Profile"
    >
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3 lg:gap-5">
        <aside className="rounded-xl border border-gray-200 bg-[#F8F8F8] p-6 text-center sm:p-8 lg:col-span-1">
          <div className="mx-auto mb-5 inline-block">
            <div
              className="flex h-24 w-24 items-center justify-center overflow-hidden rounded-full text-white"
              style={{ backgroundColor: avatarBg }}
              aria-hidden
            >
              <span className="text-3xl font-semibold leading-none tracking-tight">
                {initial}
              </span>
            </div>
          </div>
          <h3 className="text-sm font-semibold text-gray-900">{userInfo?.name}</h3>
          <p className="mt-1 truncate text-[13px] text-gray-500">{userInfo?.email}</p>

          <div className="mt-6 space-y-3 border-t border-gray-200 pt-5 text-left">
            <div className="flex items-center gap-3 text-gray-500">
              <Mail className="h-3.5 w-3.5 shrink-0" />
              <span className="truncate text-[13px]">{userInfo?.email}</span>
            </div>
            <div className="flex items-center gap-3 text-gray-500">
              <Phone className="h-3.5 w-3.5 shrink-0" />
              <span className="text-[13px]">
                {lockedPhone || "No phone added"}
              </span>
            </div>
          </div>
        </aside>

        <div className="rounded-xl border border-gray-200 bg-white p-5 sm:p-6 lg:col-span-2">
          {message.text ? (
            <motion.div
              initial={{ opacity: 0, x: -8 }}
              animate={{ opacity: 1, x: 0 }}
              role={message.type === "error" ? "alert" : "status"}
              className={`mb-5 rounded-md border px-4 py-3 text-[13px] ${
                message.type === "success"
                  ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                  : "border-red-200 bg-red-50 text-red-700"
              }`}
            >
              {message.text}
            </motion.div>
          ) : null}

          <div>
            {editing === "name" ? (
              editForm(
                "name",
                "Full name",
                <input
                  id="settings-name"
                  type="text"
                  autoFocus
                  autoComplete="name"
                  className={INPUT}
                  value={draft}
                  maxLength={80}
                  onChange={(e) => setDraft(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Escape") cancelEdit();
                  }}
                />
              )
            ) : (
              <FieldRow
                label="Full name"
                value={userInfo?.name}
                actionLabel="Edit"
                onAction={() => startEdit("name")}
              />
            )}

            <FieldRow
              label="Email address"
              value={userInfo?.email}
              hint="Used to sign in. Cannot be changed."
            />

            {phoneLocked ? (
              <FieldRow
                label="Phone number"
                value={lockedPhone}
                hint="Cannot be changed once set."
              />
            ) : editing === "phone" ? (
              editForm(
                "phone",
                "Phone number",
                <input
                  id="settings-phone"
                  type="tel"
                  inputMode="numeric"
                  autoFocus
                  autoComplete="tel-national"
                  className={INPUT}
                  value={draft}
                  placeholder="10-digit mobile"
                  maxLength={10}
                  onChange={(e) => setDraft(toIndianMobile(e.target.value))}
                  onKeyDown={(e) => {
                    if (e.key === "Escape") cancelEdit();
                  }}
                />,
                "A 10-digit Indian mobile number. It can’t be changed once saved."
              )
            ) : (
              <FieldRow
                label="Phone number"
                value="Not added"
                actionLabel="Add"
                icon={Plus}
                onAction={() => startEdit("phone")}
              />
            )}
          </div>
        </div>
      </div>
    </DashboardLayout>
  );
}
