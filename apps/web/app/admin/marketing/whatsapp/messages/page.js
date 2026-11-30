"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { toast } from "sonner";
import { adminWhatsappService } from "@/api";
import { Search } from "@/components/icons";
import { Megaphone } from "@/components/admin/LocalIcons";
import { AdminDataTable, AdminListLayout, TableCell, TableRow } from "@/components/admin/list";
import { MessageStatus, SelectBox, fieldCls, softBtn } from "@/components/admin/whatsapp/ui";
import { formatAdminDateTime } from "@/utils/formatAdminDateTime";
import { userErrorMessage } from "@/lib/userMessage";

const PAGE_SIZE = 50;

const KIND_OPTIONS = [
  { value: "", label: "All messages" },
  { value: "inbound", label: "Customer replies" },
  { value: "abandoned", label: "Abandoned cart" },
  { value: "order", label: "Order updates" },
  { value: "campaign", label: "Campaigns" },
  { value: "test", label: "Tests" },
];

const STATUS_OPTIONS = [
  { value: "", label: "Any status" },
  { value: "sent", label: "Sent" },
  { value: "delivered", label: "Delivered" },
  { value: "read", label: "Read" },
  { value: "failed", label: "Failed" },
  { value: "queued", label: "Queued" },
];

const KIND_LABEL = {
  inbound: "Reply",
  abandoned: "Abandoned cart",
  order: "Order",
  campaign: "Campaign",
  test: "Test",
};

function OptOutButton({ row, onChanged }) {
  const [busy, setBusy] = useState(false);
  const toggle = async (e) => {
    e.stopPropagation();
    setBusy(true);
    try {
      if (row.optedOut) await adminWhatsappService.optIn(row.phone);
      else await adminWhatsappService.optOut(row.phone);
      onChanged(row.phone, !row.optedOut);
      toast.success(row.optedOut ? "Subscribed again" : "Opted out of marketing");
    } catch (err) {
      toast.error(userErrorMessage(err, "Could not update."));
    } finally {
      setBusy(false);
    }
  };
  return (
    <button type="button" className="text-[12px] text-muted-foreground underline-offset-2 hover:underline" disabled={busy} onClick={toggle}>
      {row.optedOut ? "Opted out · undo" : "Opt out"}
    </button>
  );
}

export default function WhatsappMessagesPage() {
  const searchParams = useSearchParams();
  const campaignId = searchParams.get("campaignId") || "";
  const [rows, setRows] = useState([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [kind, setKind] = useState(campaignId ? "campaign" : "");
  const [status, setStatus] = useState("");
  const [phoneInput, setPhoneInput] = useState("");
  const [phone, setPhone] = useState("");
  const gen = useRef(0);

  useEffect(() => {
    const t = setTimeout(() => setPhone(phoneInput.trim()), 400);
    return () => clearTimeout(t);
  }, [phoneInput]);

  const load = useCallback(
    async (pageNum = 1) => {
      const mine = ++gen.current;
      setLoading(true);
      try {
        const res = await adminWhatsappService.listMessages({
          page: pageNum,
          limit: PAGE_SIZE,
          kind,
          status,
          phone,
          campaignId,
        });
        if (mine !== gen.current) return;
        setRows((prev) => (pageNum === 1 ? res.items || [] : [...prev, ...(res.items || [])]));
        setTotal(res.total || 0);
        setHasMore(Boolean(res.hasMore));
        setPage(pageNum);
      } catch (err) {
        if (mine === gen.current) toast.error(userErrorMessage(err, "Could not load messages."));
      } finally {
        if (mine === gen.current) setLoading(false);
      }
    },
    [kind, status, phone, campaignId]
  );

  useEffect(() => {
    void load(1);
  }, [load]);

  const onOptChanged = (changedPhone, optedOut) =>
    setRows((prev) => prev.map((r) => (r.phone === changedPhone ? { ...r, optedOut } : r)));

  return (
    <AdminListLayout
      title="WhatsApp messages"
      icon={Megaphone}
      description={
        campaignId
          ? "Messages from one campaign."
          : "Everything sent and received on the store's WhatsApp number. Replies of STOP opt the customer out of marketing automatically."
      }
      actions={
        campaignId ? (
          <Link href={`/admin/marketing/whatsapp/${campaignId}`} className={softBtn}>
            Back to campaign
          </Link>
        ) : null
      }
      filters={
        <>
          <SelectBox label="Type" value={kind} onChange={setKind} options={KIND_OPTIONS} className="w-[180px]" />
          <SelectBox label="Status" value={status} onChange={setStatus} options={STATUS_OPTIONS} className="w-[150px]" />
          <div className="relative w-[220px]">
            <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
            <input
              className={`${fieldCls} pl-8`}
              value={phoneInput}
              onChange={(e) => setPhoneInput(e.target.value)}
              placeholder="Phone number"
              aria-label="Search by phone"
            />
          </div>
          <span className="text-[13px] text-muted-foreground">{loading ? "Loading…" : `${total.toLocaleString("en-IN")} messages`}</span>
        </>
      }
    >
      <AdminDataTable
        headers={[
          { label: "Date", className: "w-[170px]" },
          { label: "Customer", className: "w-[200px]" },
          { label: "Type", className: "w-[130px]" },
          { label: "Message" },
          { label: "Status", className: "w-[220px]" },
          { label: "", className: "w-[130px]" },
        ]}
        empty={
          !loading && rows.length === 0 ? (
            <p className="px-4 py-10 text-center text-[13px] text-muted-foreground">No messages yet.</p>
          ) : hasMore ? (
            <div className="flex justify-center p-3">
              <button type="button" className={softBtn} disabled={loading} onClick={() => load(page + 1)}>
                Load more
              </button>
            </div>
          ) : null
        }
      >
        {rows.map((r) => (
          <TableRow key={r._id}>
            <TableCell className="px-3 text-[13px] text-muted-foreground">{formatAdminDateTime(r.createdAt)}</TableCell>
            <TableCell className="px-3">
              <p className="truncate text-[13px] font-medium">{r.recipientName || `+${r.phone}`}</p>
              {r.recipientName ? <p className="truncate text-[11px] text-muted-foreground">+{r.phone}</p> : null}
            </TableCell>
            <TableCell className="px-3 text-[13px]">
              {KIND_LABEL[r.kind] || r.kind}
              {r.event ? <span className="text-muted-foreground"> · {String(r.event).toLowerCase()}</span> : null}
            </TableCell>
            <TableCell className="truncate px-3 text-[13px]">
              {r.direction === "in" ? r.text : <span className="font-mono text-[12px]">{r.templateName}</span>}
            </TableCell>
            <TableCell className="px-3">
              <div className="flex min-w-0 items-center gap-2">
                <MessageStatus status={r.status} />
                {r.status === "failed" && r.errorTitle ? (
                  <span className="truncate text-[11px] text-muted-foreground" title={r.errorTitle}>
                    {r.errorCode ? `${r.errorCode}: ` : ""}
                    {r.errorTitle}
                  </span>
                ) : null}
              </div>
            </TableCell>
            <TableCell className="px-3 text-right">
              <OptOutButton row={r} onChanged={onOptChanged} />
            </TableCell>
          </TableRow>
        ))}
      </AdminDataTable>
    </AdminListLayout>
  );
}
