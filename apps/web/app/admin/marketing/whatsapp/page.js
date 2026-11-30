"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { toast } from "sonner";
import { adminWhatsappService } from "@/api";
import { Plus } from "@/components/icons";
import { Megaphone } from "@/components/admin/LocalIcons";
import { AdminDataTable, AdminListLayout, TableCell, TableRow } from "@/components/admin/list";
import { CampaignStatus, primaryBtn, softBtn } from "@/components/admin/whatsapp/ui";
import { audienceLabel, campaignFunnel } from "@/lib/whatsappTemplate";
import { formatAdminDateTime } from "@/utils/formatAdminDateTime";
import { userErrorMessage } from "@/lib/userMessage";

const PAGE_SIZE = 50;

export default function WhatsappCampaignsPage() {
  const router = useRouter();
  const [rows, setRows] = useState([]);
  const [page, setPage] = useState(1);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async (pageNum = 1) => {
    setLoading(true);
    try {
      const res = await adminWhatsappService.listCampaigns({ page: pageNum, limit: PAGE_SIZE });
      setRows((prev) => (pageNum === 1 ? res.items || [] : [...prev, ...(res.items || [])]));
      setHasMore(Boolean(res.hasMore));
      setPage(pageNum);
    } catch (err) {
      toast.error(userErrorMessage(err, "Could not load campaigns."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load(1);
  }, [load]);

  // Refresh while anything is sending so the counts move.
  useEffect(() => {
    if (!rows.some((r) => r.status === "sending")) return undefined;
    const t = setInterval(() => void load(1), 10000);
    return () => clearInterval(t);
  }, [rows, load]);

  return (
    <AdminListLayout
      title="WhatsApp campaigns"
      icon={Megaphone}
      description="Send an approved marketing template to a customer segment. Customers who replied STOP or turned WhatsApp off in their account are left out."
      actions={
        <>
          <Link href="/admin/settings/integrations/whatsapp" className={softBtn}>
            Settings
          </Link>
          <Link href="/admin/marketing/whatsapp/new" className={primaryBtn}>
            <Plus className="size-3.5" /> Create campaign
          </Link>
        </>
      }
    >
      <AdminDataTable
        headers={[
          { label: "Campaign" },
          { label: "Status", className: "w-[120px]" },
          { label: "Audience", className: "w-[220px]" },
          { label: "Sent", align: "right", className: "w-[80px]" },
          { label: "Delivered", align: "right", className: "w-[100px]" },
          { label: "Read", align: "right", className: "w-[90px]" },
          { label: "Failed", align: "right", className: "w-[80px]" },
          { label: "Date", className: "w-[170px]" },
        ]}
        empty={
          !loading && rows.length === 0 ? (
            <p className="px-4 py-10 text-center text-[13px] text-muted-foreground">
              No campaigns yet. Create one to message your customers on WhatsApp.
            </p>
          ) : hasMore ? (
            <div className="flex justify-center p-3">
              <button type="button" className={softBtn} disabled={loading} onClick={() => load(page + 1)}>
                Load more
              </button>
            </div>
          ) : null
        }
      >
        {rows.map((c) => {
          const f = campaignFunnel(c.counts);
          return (
            <TableRow key={c._id} className="cursor-pointer" onClick={() => router.push(`/admin/marketing/whatsapp/${c._id}`)}>
              <TableCell className="px-3">
                <p className="truncate text-[13px] font-medium">{c.name}</p>
                <p className="truncate font-mono text-[11px] text-muted-foreground">{c.templateName}</p>
              </TableCell>
              <TableCell className="px-3">
                <CampaignStatus status={c.status} />
              </TableCell>
              <TableCell className="truncate px-3 text-[13px] text-muted-foreground">{audienceLabel(c.audience)}</TableCell>
              <TableCell className="px-3 text-right tabular-nums">{f.sent}</TableCell>
              <TableCell className="px-3 text-right tabular-nums">{f.sent ? `${f.deliveredRate}%` : "—"}</TableCell>
              <TableCell className="px-3 text-right tabular-nums">{f.sent ? `${f.readRate}%` : "—"}</TableCell>
              <TableCell className="px-3 text-right tabular-nums">{f.failed}</TableCell>
              <TableCell className="px-3 text-[13px] text-muted-foreground">
                {formatAdminDateTime(c.startedAt || c.scheduledAt || c.createdAt)}
              </TableCell>
            </TableRow>
          );
        })}
      </AdminDataTable>
    </AdminListLayout>
  );
}
