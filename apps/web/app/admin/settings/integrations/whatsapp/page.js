"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import { adminWhatsappService } from "@/api";
import { Switch } from "@/components/ui/switch";
import { Check, RefreshCw, Send, X } from "@/components/icons";
import { useProductSaveBarStore } from "@/store/useProductSaveBarStore";
import { userErrorMessage } from "@/lib/userMessage";
import { formatAdminDateTime } from "@/utils/formatAdminDateTime";
import {
  approvedTemplates,
  hasMediaHeader,
  parseTemplateKey,
  templateKey,
  templateShape,
} from "@/lib/whatsappTemplate";
import {
  CopyRow,
  Field,
  Section,
  SelectBox,
  fieldCls,
  softBtn,
  primaryBtn,
} from "@/components/admin/whatsapp/ui";

const ORDER_EVENTS = [
  { key: "CONFIRMED", label: "Order confirmed", description: "When an order is paid. Body: name, order number, amount." },
  { key: "SHIPPED", label: "Order shipped", description: "When the order ships. Body: name, order number, AWB." },
  { key: "DELIVERED", label: "Order delivered", description: "When delivery is complete. Body: name, order number." },
  { key: "CANCELLED", label: "Order cancelled", description: "When an admin cancels. Body: name, order number." },
];

const CREDENTIALS = [
  { key: "accessToken", label: "Access token", env: "WHATSAPP_ACCESS_TOKEN" },
  { key: "phoneNumberId", label: "Phone number ID", env: "WHATSAPP_PHONE_NUMBER_ID" },
  { key: "wabaId", label: "WhatsApp Business account ID", env: "WHATSAPP_WABA_ID" },
  { key: "appSecret", label: "App secret (webhook signatures)", env: "WHATSAPP_APP_SECRET" },
  { key: "verifyToken", label: "Webhook verify token", env: "WHATSAPP_VERIFY_TOKEN" },
];

function TemplateInputs({ value, onChange, disabled, names }) {
  return (
    <div className="grid grid-cols-[1fr_96px] gap-2">
      <input
        className={fieldCls}
        list="wa-template-names"
        value={value.template}
        disabled={disabled}
        onChange={(e) => onChange({ ...value, template: e.target.value.trim().toLowerCase() })}
        aria-label="Template name"
        placeholder="template_name"
      />
      <input
        className={fieldCls}
        value={value.language}
        disabled={disabled}
        onChange={(e) => onChange({ ...value, language: e.target.value.trim() })}
        aria-label="Template language"
        placeholder="en"
      />
      <datalist id="wa-template-names">
        {names.map((n) => (
          <option key={n} value={n} />
        ))}
      </datalist>
    </div>
  );
}

function ConnectionCard({ data }) {
  const phone = data?.phone;
  return (
    <Section
      title="Connection"
      description="Credentials come from the server .env. Change them there and restart the API."
    >
      {phone?.ok ? (
        <div className="grid grid-cols-2 gap-3 rounded-lg border border-border p-4 text-[13px] sm:grid-cols-4">
          <div>
            <p className="text-muted-foreground">Number</p>
            <p className="font-medium">{phone.displayPhoneNumber || "—"}</p>
          </div>
          <div>
            <p className="text-muted-foreground">Display name</p>
            <p className="font-medium">{phone.verifiedName || "—"}</p>
          </div>
          <div>
            <p className="text-muted-foreground">Quality rating</p>
            <p className="font-medium">{phone.qualityRating || "—"}</p>
          </div>
          <div>
            <p className="text-muted-foreground">Messaging limit</p>
            <p className="font-medium">{phone.messagingLimitTier || "—"}</p>
          </div>
        </div>
      ) : data?.configured ? (
        <p className="rounded-lg border border-border p-4 text-[13px] text-destructive">
          Could not reach WhatsApp: {phone?.error || "unknown error"}
        </p>
      ) : null}
      <div className="divide-y divide-border overflow-hidden rounded-lg border border-border">
        {CREDENTIALS.map((c) => {
          const value = data?.credentials?.[c.key];
          return (
            <div key={c.key} className="flex items-center justify-between gap-3 px-4 py-2.5 text-[13px]">
              <div className="min-w-0">
                <p className="font-medium text-foreground">{c.label}</p>
                <p className="font-mono text-[11px] text-muted-foreground">{c.env}</p>
              </div>
              {value ? (
                <span className="inline-flex items-center gap-1 text-[12px] text-foreground">
                  <Check className="size-3.5" /> {typeof value === "string" ? value : "Set"}
                </span>
              ) : (
                <span className="inline-flex items-center gap-1 text-[12px] text-muted-foreground">
                  <X className="size-3.5" /> Missing
                </span>
              )}
            </div>
          );
        })}
      </div>
    </Section>
  );
}

function TestSendCard({ templates, disabled }) {
  const approved = useMemo(() => approvedTemplates(templates), [templates]);
  const [phone, setPhone] = useState("");
  const [key, setKey] = useState("");
  const [params, setParams] = useState([]);
  const [headerMediaUrl, setHeaderMediaUrl] = useState("");
  const [buttonParam, setButtonParam] = useState("");
  const [sending, setSending] = useState(false);

  const template = approved.find((t) => templateKey(t) === key) || null;
  const shape = template ? templateShape(template) : null;

  useEffect(() => {
    setParams((prev) => (shape ? shape.bodyVars.map((_, i) => prev[i] || "") : []));
  }, [key]);

  const send = async () => {
    const { name, language } = parseTemplateKey(key);
    setSending(true);
    try {
      await adminWhatsappService.testSend({
        phone,
        templateName: name,
        language,
        params,
        headerMediaUrl: headerMediaUrl || null,
        buttonParam: buttonParam || null,
      });
      toast.success("Sent. Check the message log for delivery.");
    } catch (err) {
      toast.error(userErrorMessage(err, "Could not send the test message."));
    } finally {
      setSending(false);
    }
  };

  return (
    <Section title="Send a test" description="Sends one approved template to a number you choose.">
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Phone (with country code)">
          <input className={fieldCls} value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="+91 98765 43210" />
        </Field>
        <Field label="Template">
          <SelectBox
            label="Template"
            value={key}
            onChange={setKey}
            options={[
              { value: "", label: approved.length ? "Choose a template" : "Sync templates first" },
              ...approved.map((t) => ({ value: templateKey(t), label: `${t.name} (${t.language})` })),
            ]}
          />
        </Field>
        {shape && hasMediaHeader(shape) ? (
          <Field label={`Header ${shape.headerFormat.toLowerCase()} URL`} className="sm:col-span-2">
            <input className={fieldCls} value={headerMediaUrl} onChange={(e) => setHeaderMediaUrl(e.target.value)} placeholder="https://…/photo.jpg" />
          </Field>
        ) : null}
        {shape?.bodyVars.map((name, i) => (
          <Field key={name} label={`Variable {{${name}}}`}>
            <input
              className={fieldCls}
              value={params[i] || ""}
              onChange={(e) => setParams((prev) => prev.map((p, j) => (j === i ? e.target.value : p)))}
            />
          </Field>
        ))}
        {shape?.urlButton ? (
          <Field label={`Button "${shape.urlButton.text}" URL ending`} hint={shape.urlButton.url}>
            <input className={fieldCls} value={buttonParam} onChange={(e) => setButtonParam(e.target.value)} />
          </Field>
        ) : null}
      </div>
      <button type="button" className={primaryBtn} disabled={disabled || sending || !phone || !key} onClick={send}>
        <Send className="size-3.5" /> {sending ? "Sending…" : "Send test"}
      </button>
    </Section>
  );
}

export default function WhatsappSettingsPage() {
  const [data, setData] = useState(null);
  const [prefs, setPrefs] = useState(null);
  const [snapshot, setSnapshot] = useState(null);
  const [templates, setTemplates] = useState({ items: [], syncedAt: null });
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [syncing, setSyncing] = useState(false);

  const showSaveBar = useProductSaveBarStore((s) => s.show);
  const hideSaveBar = useProductSaveBarStore((s) => s.hide);
  const setSaveBarSaving = useProductSaveBarStore((s) => s.setSaving);
  const saveRef = useRef(null);
  const discardRef = useRef(null);

  const dirty = useMemo(
    () => Boolean(prefs && snapshot && JSON.stringify(prefs) !== JSON.stringify(snapshot)),
    [prefs, snapshot]
  );

  useEffect(() => {
    Promise.all([adminWhatsappService.getSettings(), adminWhatsappService.getTemplates()])
      .then(([settings, tpl]) => {
        setData(settings);
        setPrefs(settings.prefs);
        setSnapshot(settings.prefs);
        setTemplates(tpl || { items: [] });
      })
      .catch((err) => toast.error(userErrorMessage(err, "Could not load WhatsApp settings.")))
      .finally(() => setLoading(false));
  }, []);

  const save = async () => {
    setSaving(true);
    try {
      const res = await adminWhatsappService.saveSettings(prefs);
      setPrefs(res.prefs);
      setSnapshot(res.prefs);
      toast.success("WhatsApp settings saved");
    } catch (err) {
      toast.error(userErrorMessage(err, "Could not save WhatsApp settings."));
    } finally {
      setSaving(false);
    }
  };
  saveRef.current = () => void save();
  discardRef.current = () => snapshot && setPrefs(snapshot);

  useEffect(() => {
    if (!dirty) {
      hideSaveBar();
      return undefined;
    }
    showSaveBar({ saving, onSave: () => saveRef.current?.(), onDiscard: () => discardRef.current?.() });
    return () => hideSaveBar();
  }, [dirty, saving, hideSaveBar, showSaveBar]);

  useEffect(() => {
    setSaveBarSaving(saving);
  }, [saving, setSaveBarSaving]);

  const sync = async () => {
    setSyncing(true);
    try {
      const res = await adminWhatsappService.syncTemplates();
      setTemplates({ items: res.items || [], syncedAt: res.syncedAt });
      toast.success(`Synced ${res.items?.length || 0} templates`);
    } catch (err) {
      toast.error(userErrorMessage(err, "Could not sync templates."));
    } finally {
      setSyncing(false);
    }
  };

  const templateNames = useMemo(
    () => [...new Set((templates.items || []).map((t) => t.name))].sort(),
    [templates]
  );

  const busy = loading || saving || !prefs;
  const setAbandoned = (patch) => setPrefs((p) => ({ ...p, abandoned: { ...p.abandoned, ...patch } }));
  const setOrder = (event, patch) =>
    setPrefs((p) => ({ ...p, orders: { ...p.orders, [event]: { ...p.orders[event], ...patch } } }));

  return (
    <div className="w-full space-y-6">
      <div>
        <h1 className="admin-page-title text-[1.25rem] font-semibold leading-6 tracking-[-0.00833em] text-(--p-color-text)">
          WhatsApp
        </h1>
        <p className="mt-1 text-[13px] text-(--p-color-text-secondary)">
          Abandoned-cart reminders, order updates and campaigns through the WhatsApp Cloud API.
        </p>
      </div>

      <ConnectionCard data={data} />

      <Section
        title="Webhook"
        description='In the Meta App Dashboard → WhatsApp → Configuration, paste this URL with your verify token and subscribe to the "messages" field. It tracks delivery and read receipts and handles STOP replies.'
      >
        <div className="overflow-hidden rounded-lg border border-border">
          <CopyRow label="Callback URL" value={data?.webhookUrl || ""} />
        </div>
      </Section>

      <Section title="Automatic messages">
        <div className="flex items-center justify-between gap-4 rounded-lg border border-border px-4 py-3.5">
          <div>
            <p className="text-[13px] font-medium">Send WhatsApp messages</p>
            <p className="mt-0.5 text-[12px] text-muted-foreground">Master switch for the reminders and updates below.</p>
          </div>
          <Switch
            checked={!!prefs?.enabled}
            disabled={busy}
            onCheckedChange={(v) => setPrefs((p) => ({ ...p, enabled: !!v }))}
            aria-label="Send WhatsApp messages"
          />
        </div>

        <div className="space-y-3 rounded-lg border border-border px-4 py-3.5">
          <div className="flex items-center justify-between gap-4">
            <div>
              <p className="text-[13px] font-medium">Abandoned cart reminder</p>
              <p className="mt-0.5 text-[12px] text-muted-foreground">
                Sent with the recovery email. Body: first name, pieces, amount. Image header; URL button ending is the recovery token
                (https://…/cart/recover?token={"{{1}}"}).
              </p>
            </div>
            <Switch
              checked={!!prefs?.abandoned?.enabled}
              disabled={busy}
              onCheckedChange={(v) => setAbandoned({ enabled: !!v })}
              aria-label="Abandoned cart reminder"
            />
          </div>
          {prefs ? (
            <div className="grid gap-3 sm:grid-cols-[160px_1fr]">
              <Field label="Send after (minutes)">
                <input
                  type="number"
                  min={1}
                  max={1440}
                  className={fieldCls}
                  value={prefs.abandoned.minutes}
                  disabled={busy}
                  onChange={(e) => setAbandoned({ minutes: Number(e.target.value) || 1 })}
                />
              </Field>
              <Field label="Template and language">
                <TemplateInputs
                  names={templateNames}
                  disabled={busy}
                  value={prefs.abandoned}
                  onChange={(v) => setAbandoned({ template: v.template, language: v.language })}
                />
              </Field>
            </div>
          ) : null}
        </div>

        <div className="divide-y divide-border overflow-hidden rounded-lg border border-border">
          {ORDER_EVENTS.map((event) => {
            const cfg = prefs?.orders?.[event.key];
            return (
              <div key={event.key} className="space-y-3 px-4 py-3.5">
                <div className="flex items-center justify-between gap-4">
                  <div>
                    <p className="text-[13px] font-medium">{event.label}</p>
                    <p className="mt-0.5 text-[12px] text-muted-foreground">
                      {event.description} Optional URL button ending: the order id (/account/orders/{"{{1}}"}).
                    </p>
                  </div>
                  <Switch
                    checked={!!cfg?.enabled}
                    disabled={busy}
                    onCheckedChange={(v) => setOrder(event.key, { enabled: !!v })}
                    aria-label={event.label}
                  />
                </div>
                {cfg ? (
                  <TemplateInputs
                    names={templateNames}
                    disabled={busy}
                    value={cfg}
                    onChange={(v) => setOrder(event.key, { template: v.template, language: v.language })}
                  />
                ) : null}
              </div>
            );
          })}
        </div>
      </Section>

      <Section
        title="Templates"
        description={
          templates.syncedAt
            ? `Last synced ${formatAdminDateTime(templates.syncedAt)}. Create or edit templates in WhatsApp Manager, then sync.`
            : "Create templates in WhatsApp Manager, then sync them here."
        }
        action={
          <button type="button" className={softBtn} onClick={sync} disabled={syncing || !data?.configured}>
            <RefreshCw className={`size-3.5 ${syncing ? "animate-spin" : ""}`} /> {syncing ? "Syncing…" : "Sync from Meta"}
          </button>
        }
      >
        {templates.items?.length ? (
          <div className="divide-y divide-border overflow-hidden rounded-lg border border-border">
            {templates.items.map((t) => (
              <div key={`${t.name}-${t.language}`} className="grid grid-cols-[1fr_auto] items-center gap-3 px-4 py-2.5 text-[13px] sm:grid-cols-[1fr_80px_110px_100px]">
                <p className="truncate font-mono text-[12px]">{t.name}</p>
                <p className="text-muted-foreground">{t.language}</p>
                <p className="hidden text-muted-foreground sm:block">{String(t.category || "").toLowerCase()}</p>
                <p className="hidden text-right sm:block">{String(t.status || "").toLowerCase()}</p>
              </div>
            ))}
          </div>
        ) : (
          <p className="text-[13px] text-muted-foreground">No templates synced yet.</p>
        )}
      </Section>

      <TestSendCard templates={templates.items} disabled={!data?.configured} />
    </div>
  );
}
