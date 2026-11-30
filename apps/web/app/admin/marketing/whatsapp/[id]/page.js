"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { toast } from "sonner";
import { adminWhatsappService } from "@/api";
import { ArrowLeft } from "@/components/icons";
import { Spinner } from "@/components/ui/spinner";
import { AdminMetricRow } from "@/components/admin/list";
import CampaignEditor from "@/components/admin/whatsapp/CampaignEditor";
import { CampaignStatus, Field, Section, fieldCls, primaryBtn, softBtn } from "@/components/admin/whatsapp/ui";
import { audienceLabel, campaignFunnel } from "@/lib/whatsappTemplate";
import { formatAdminDateTime } from "@/utils/formatAdminDateTime";
import { userErrorMessage } from "@/lib/userMessage";

function ScheduleControls({ campaign, onChange }) {
  const [when, setWhen] = useState("");
  const [busy, setBusy] = useState(false);

  const act = async (fn, success) => {
    setBusy(true);
    try {
      onChange(await fn());
      toast.success(success);
    } catch (err) {
      toast.error(userErrorMessage(err, "Something went wrong."));
    } finally {
      setBusy(false);
    }
  };

  const sendNow = () => {
    if (!window.confirm(`Send "${campaign.name}" to the whole audience now? This can't be undone.`)) return;
    void act(() => adminWhatsappService.sendCampaign(campaign._id), "Sending started");
  };

  const schedule = () => {
    const date = new Date(when);
    if (Number.isNaN(date.getTime())) return toast.error("Pick a date and time.");
    void act(() => adminWhatsappService.scheduleCampaign(campaign._id, date.toISOString()), "Campaign scheduled");
  };

  return (
    <Section
      title="Send"
      description={
        campaign.status === "scheduled"
          ? `Scheduled for ${formatAdminDateTime(campaign.scheduledAt)}. Recipients are picked when it starts.`
          : "Recipients are picked when sending starts. Save your changes first."
      }
    >
      <div className="flex flex-wrap items-end gap-2">
        <button type="button" className={primaryBtn} disabled={busy} onClick={sendNow}>
          Send now
        </button>
        <Field label="Or schedule (your local time)" className="min-w-[220px]">
          <input type="datetime-local" className={fieldCls} value={when} onChange={(e) => setWhen(e.target.value)} />
        </Field>
        <button type="button" className={softBtn} disabled={busy || !when} onClick={schedule}>
          Schedule
        </button>
        {campaign.status === "scheduled" ? (
          <button
            type="button"
            className={softBtn}
            disabled={busy}
            onClick={() => act(() => adminWhatsappService.cancelCampaign(campaign._id), "Campaign cancelled")}
          >
            Cancel schedule
          </button>
        ) : null}
      </div>
    </Section>
  );
}

function CampaignStats({ campaign, onChange }) {
  const f = campaignFunnel(campaign.counts);
  const [busy, setBusy] = useState(false);

  const cancel = async () => {
    if (!window.confirm("Stop sending? Messages already sent can't be recalled.")) return;
    setBusy(true);
    try {
      onChange(await adminWhatsappService.cancelCampaign(campaign._id));
      toast.success("Campaign cancelled");
    } catch (err) {
      toast.error(userErrorMessage(err, "Could not cancel."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <AdminMetricRow
        items={[
          { label: "Recipients", value: f.total.toLocaleString("en-IN"), hint: campaign.queued ? `${campaign.queued} still queued` : undefined },
          { label: "Delivered", value: `${f.deliveredRate}%`, hint: `${f.delivered} of ${f.sent} sent` },
          { label: "Read", value: `${f.readRate}%`, hint: `${f.read} of ${f.sent} sent` },
          { label: "Failed", value: f.failed.toLocaleString("en-IN") },
        ]}
      />
      <Section
        title="Details"
        action={
          campaign.status === "sending" ? (
            <button type="button" className={softBtn} disabled={busy} onClick={cancel}>
              Stop sending
            </button>
          ) : null
        }
      >
        <dl className="grid gap-3 text-[13px] sm:grid-cols-2">
          <div>
            <dt className="text-muted-foreground">Template</dt>
            <dd className="font-mono text-[12px]">
              {campaign.templateName} ({campaign.language})
            </dd>
          </div>
          <div>
            <dt className="text-muted-foreground">Audience</dt>
            <dd>{audienceLabel(campaign.audience)}</dd>
          </div>
          <div>
            <dt className="text-muted-foreground">Started</dt>
            <dd>{formatAdminDateTime(campaign.startedAt) || "—"}</dd>
          </div>
          <div>
            <dt className="text-muted-foreground">Finished</dt>
            <dd>{formatAdminDateTime(campaign.completedAt) || "—"}</dd>
          </div>
        </dl>
        <Link href={`/admin/marketing/whatsapp/messages?campaignId=${campaign._id}`} className={`${softBtn} w-fit`}>
          View messages
        </Link>
      </Section>
      {campaign.failures?.length ? (
        <Section title="Why messages failed">
          <div className="divide-y divide-border overflow-hidden rounded-lg border border-border">
            {campaign.failures.map((row, i) => (
              <div key={i} className="flex items-center justify-between gap-3 px-4 py-2.5 text-[13px]">
                <p className="min-w-0">
                  {row.code ? <span className="mr-2 font-mono text-[12px] text-muted-foreground">{row.code}</span> : null}
                  {row.title || "Unknown error"}
                </p>
                <span className="tabular-nums">{row.count}</span>
              </div>
            ))}
          </div>
        </Section>
      ) : null}
    </div>
  );
}

export default function WhatsappCampaignPage() {
  const { id } = useParams();
  const router = useRouter();
  const [campaign, setCampaign] = useState(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    try {
      setCampaign(await adminWhatsappService.getCampaign(id));
    } catch (err) {
      toast.error(userErrorMessage(err, "Could not load the campaign."));
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (campaign?.status !== "sending") return undefined;
    const t = setInterval(() => void load(), 5000);
    return () => clearInterval(t);
  }, [campaign?.status, load]);

  const remove = async () => {
    if (!window.confirm("Delete this draft?")) return;
    try {
      await adminWhatsappService.deleteCampaign(id);
      router.replace("/admin/marketing/whatsapp");
    } catch (err) {
      toast.error(userErrorMessage(err, "Could not delete."));
    }
  };

  if (loading) {
    return (
      <div className="flex justify-center py-20">
        <Spinner />
      </div>
    );
  }
  if (!campaign) return <p className="text-[13px] text-muted-foreground">Campaign not found.</p>;

  const editable = campaign.status === "draft" || campaign.status === "scheduled";

  return (
    <div className="w-full space-y-5">
      <div className="flex items-center gap-2">
        <Link href="/admin/marketing/whatsapp" aria-label="Back to campaigns" className="rounded-md p-1 hover:bg-muted">
          <ArrowLeft className="size-4" />
        </Link>
        <h1 className="admin-page-title truncate text-[1.25rem] font-semibold leading-6 tracking-[-0.00833em] text-(--p-color-text)">
          {campaign.name}
        </h1>
        <CampaignStatus status={campaign.status} />
      </div>

      {editable ? (
        <>
          <CampaignEditor
            key={campaign.updatedAt}
            campaign={campaign}
            onSaved={(c) => setCampaign((prev) => ({ ...prev, ...c }))}
            footer={
              campaign.status === "draft" ? (
                <button type="button" className={softBtn} onClick={remove}>
                  Delete draft
                </button>
              ) : null
            }
          />
          <ScheduleControls campaign={campaign} onChange={(c) => setCampaign((prev) => ({ ...prev, ...c }))} />
        </>
      ) : (
        <CampaignStats campaign={campaign} onChange={(c) => setCampaign((prev) => ({ ...prev, ...c }))} />
      )}
    </div>
  );
}
