"use client";

import { toast } from "sonner";
import { ChevronsUpDown } from "@/components/icons";
import { AdminStatusText } from "@/components/admin/list";
import { messageStatusMeta, campaignStatusMeta } from "@/lib/whatsappTemplate";

export const fieldCls =
  "h-8 w-full rounded-lg border border-(--p-color-input-border)/50 bg-white px-3 text-[0.8125rem] text-(--p-color-text) outline-none transition-shadow placeholder:text-(--p-color-text-tertiary) focus:border-(--p-color-text) focus:shadow-[0_0_0_1px_#303030] disabled:opacity-60";

export const softBtn =
  "admin-btn-secondary inline-flex h-8 shrink-0 items-center justify-center gap-1.5 rounded-lg px-3 text-[0.8125rem] font-medium text-(--p-color-text) transition-colors disabled:opacity-60";

export const primaryBtn =
  "inline-flex h-8 shrink-0 items-center justify-center gap-1.5 rounded-lg bg-(--p-color-button-primary-bg) px-3 text-[0.8125rem] font-medium text-white transition-colors hover:bg-(--p-color-button-primary-bg-hover) disabled:opacity-60";

export function Section({ title, description, action, children }) {
  return (
    <section className="admin-surface space-y-4 rounded-xl bg-card p-5 text-card-foreground">
      {title || action ? (
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            {title ? <h2 className="admin-card-heading">{title}</h2> : null}
            {description ? (
              <p className="mt-1 text-[12px] leading-5 text-muted-foreground">{description}</p>
            ) : null}
          </div>
          {action}
        </div>
      ) : null}
      {children}
    </section>
  );
}

export function Field({ label, hint, children, className = "" }) {
  return (
    <label className={`block space-y-1.5 ${className}`}>
      <span className="text-[13px] font-medium text-muted-foreground">{label}</span>
      {children}
      {hint ? <span className="block text-[12px] text-muted-foreground">{hint}</span> : null}
    </label>
  );
}

export function SelectBox({ value, onChange, options, label, disabled, className = "" }) {
  return (
    <div className={`relative ${className}`}>
      <select
        aria-label={label}
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value)}
        className={`${fieldCls} appearance-none pr-8`}
      >
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
      <ChevronsUpDown className="pointer-events-none absolute top-1/2 right-2.5 size-3.5 -translate-y-1/2 text-(--p-color-text-secondary)" />
    </div>
  );
}

export function CopyRow({ label, value }) {
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(value);
      toast.success("Copied");
    } catch {
      toast.error("Could not copy");
    }
  };
  return (
    <div className="flex items-center justify-between gap-3 bg-card px-4 py-3">
      <div className="min-w-0">
        <p className="text-[13px] font-medium text-foreground">{label}</p>
        <p className="mt-0.5 truncate font-mono text-[12px] text-muted-foreground">{value}</p>
      </div>
      <button
        type="button"
        onClick={copy}
        className="shrink-0 rounded-md border border-border px-2.5 py-1 text-[12px] font-medium hover:bg-muted"
      >
        Copy
      </button>
    </div>
  );
}

export function MessageStatus({ status }) {
  const meta = messageStatusMeta(status);
  return <AdminStatusText tone={meta.tone}>{meta.label}</AdminStatusText>;
}

export function CampaignStatus({ status }) {
  const meta = campaignStatusMeta(status);
  return <AdminStatusText tone={meta.tone}>{meta.label}</AdminStatusText>;
}

/** WhatsApp-style bubble preview of a template send. */
export function TemplatePreview({ shape, body, headerMediaUrl }) {
  if (!shape) return null;
  const media = ["IMAGE", "VIDEO", "DOCUMENT"].includes(shape.headerFormat);
  return (
    <div className="rounded-xl bg-[#efeae2] p-4">
      <div className="max-w-[320px] overflow-hidden rounded-lg bg-white text-[13px] shadow-sm">
        {media ? (
          headerMediaUrl && shape.headerFormat === "IMAGE" ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={headerMediaUrl} alt="" className="aspect-[1.91/1] w-full object-cover" />
          ) : (
            <div className="flex aspect-[1.91/1] items-center justify-center bg-muted text-[12px] text-muted-foreground">
              {shape.headerFormat.toLowerCase()} header
            </div>
          )
        ) : shape.headerText ? (
          <p className="px-3 pt-2 font-semibold">{shape.headerText}</p>
        ) : null}
        <p className="whitespace-pre-wrap px-3 py-2 leading-5">{body}</p>
        {shape.footerText ? (
          <p className="px-3 pb-2 text-[11px] text-muted-foreground">{shape.footerText}</p>
        ) : null}
        {shape.buttons.length ? (
          <div className="divide-y divide-border border-t border-border">
            {shape.buttons.map((b, i) => (
              <p key={i} className="py-2 text-center text-[13px] font-medium text-[#00a5f4]">
                {b.text}
              </p>
            ))}
          </div>
        ) : null}
      </div>
    </div>
  );
}
