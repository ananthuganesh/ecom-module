"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { toast } from "sonner";
import { adminWhatsappService } from "@/api";
import { Send } from "@/components/icons";
import { userErrorMessage } from "@/lib/userMessage";
import {
  AUDIENCE_SEGMENTS,
  approvedTemplates,
  hasMediaHeader,
  missingParams,
  paramsForTemplate,
  parseTemplateKey,
  renderPreview,
  templateKey,
  templateShape,
  testParams,
  tierLimit,
} from "@/lib/whatsappTemplate";
import { Field, Section, SelectBox, TemplatePreview, fieldCls, primaryBtn, softBtn } from "./ui";

const SOURCE_OPTIONS = [
  { value: "firstName", label: "Customer first name" },
  { value: "name", label: "Customer full name" },
  { value: "static", label: "Text" },
];

function emptyForm() {
  return {
    name: "",
    templateKey: "",
    params: [],
    headerMediaUrl: "",
    buttonParam: "",
    audience: { segment: "all", days: 30 },
  };
}

function formFromCampaign(c) {
  if (!c) return emptyForm();
  return {
    name: c.name || "",
    templateKey: templateKey({ name: c.templateName, language: c.language }),
    params: c.params || [],
    headerMediaUrl: c.headerMediaUrl || "",
    buttonParam: c.buttonParam || "",
    audience: { days: 30, ...(c.audience || { segment: "all" }) },
  };
}

/** Create / edit a draft campaign. `onSaved(campaign)` after create or update. */
export default function CampaignEditor({ campaign, onSaved, footer }) {
  const [form, setForm] = useState(() => formFromCampaign(campaign));
  const [templates, setTemplates] = useState([]);
  const [tier, setTier] = useState(null);
  const [audienceCount, setAudienceCount] = useState(null);
  const [saving, setSaving] = useState(false);
  const [testPhone, setTestPhone] = useState("");
  const [testing, setTesting] = useState(false);

  useEffect(() => {
    adminWhatsappService
      .getTemplates()
      .then((res) => setTemplates(approvedTemplates(res?.items || [])))
      .catch(() => toast.error("Could not load templates."));
    adminWhatsappService
      .getSettings()
      .then((s) => setTier(tierLimit(s?.phone?.messagingLimitTier)))
      .catch(() => {});
  }, []);

  const template = templates.find((t) => templateKey(t) === form.templateKey) || null;
  const shape = useMemo(() => (template ? templateShape(template) : null), [template]);

  // Size params to the chosen template.
  useEffect(() => {
    if (!shape) return;
    setForm((f) => ({ ...f, params: paramsForTemplate(shape, f.params) }));
  }, [shape]);

  // Live audience count (debounced).
  const audienceJson = JSON.stringify(form.audience);
  useEffect(() => {
    setAudienceCount(null);
    const t = setTimeout(() => {
      adminWhatsappService
        .previewAudience(JSON.parse(audienceJson))
        .then((res) => setAudienceCount(res?.count ?? null))
        .catch(() => setAudienceCount(null));
    }, 350);
    return () => clearTimeout(t);
  }, [audienceJson]);

  const set = (patch) => setForm((f) => ({ ...f, ...patch }));
  const setParam = (i, patch) =>
    setForm((f) => ({ ...f, params: f.params.map((p, j) => (j === i ? { ...p, ...patch } : p)) }));
  const segment = AUDIENCE_SEGMENTS.find((s) => s.value === form.audience.segment) || AUDIENCE_SEGMENTS[0];

  const missing = missingParams(form.params);
  const problems = [
    !form.name.trim() && "Give the campaign a name.",
    !template && "Choose a template.",
    missing.length > 0 && "Fill in every text variable.",
    shape && hasMediaHeader(shape) && !form.headerMediaUrl.trim() && "This template needs a header media URL.",
    shape?.urlButton && !form.buttonParam.trim() && "This template's button needs a URL ending.",
  ].filter(Boolean);

  const payload = () => {
    const { name, language } = parseTemplateKey(form.templateKey);
    return {
      name: form.name.trim(),
      templateName: name,
      language: language || "en",
      params: form.params,
      headerMediaUrl: form.headerMediaUrl.trim() || null,
      buttonParam: form.buttonParam.trim() || null,
      audience: segment.needsDays ? form.audience : { segment: form.audience.segment },
    };
  };

  const save = async () => {
    setSaving(true);
    try {
      const saved = campaign?._id
        ? await adminWhatsappService.updateCampaign(campaign._id, payload())
        : await adminWhatsappService.createCampaign(payload());
      toast.success("Campaign saved");
      onSaved?.(saved);
    } catch (err) {
      toast.error(userErrorMessage(err, "Could not save the campaign."));
    } finally {
      setSaving(false);
    }
  };

  const sendTest = async () => {
    const { name, language } = parseTemplateKey(form.templateKey);
    setTesting(true);
    try {
      await adminWhatsappService.testSend({
        phone: testPhone,
        templateName: name,
        language,
        params: testParams(form.params),
        headerMediaUrl: form.headerMediaUrl.trim() || null,
        buttonParam: form.buttonParam.trim() || null,
      });
      toast.success("Test sent");
    } catch (err) {
      toast.error(userErrorMessage(err, "Could not send the test."));
    } finally {
      setTesting(false);
    }
  };

  return (
    <div className="grid gap-6 xl:grid-cols-[1fr_360px]">
      <div className="space-y-6">
        <Section title="Message">
          <Field label="Campaign name" hint="Only staff see this.">
            <input className={fieldCls} value={form.name} maxLength={120} onChange={(e) => set({ name: e.target.value })} placeholder="Drop 07 launch" />
          </Field>
          <Field
            label="Template"
            hint={
              templates.length ? (
                "Approved templates only. Marketing templates are listed first."
              ) : (
                <>
                  No approved templates yet.{" "}
                  <Link href="/admin/settings/integrations/whatsapp" className="underline">
                    Sync them in settings
                  </Link>
                  .
                </>
              )
            }
          >
            <SelectBox
              label="Template"
              value={form.templateKey}
              onChange={(v) => set({ templateKey: v })}
              options={[
                { value: "", label: "Choose a template" },
                ...templates.map((t) => ({
                  value: templateKey(t),
                  label: `${t.name} (${t.language}) · ${String(t.category || "").toLowerCase()}`,
                })),
              ]}
            />
          </Field>
          {template && String(template.category).toUpperCase() !== "MARKETING" ? (
            <p className="text-[12px] text-muted-foreground">
              This is a {String(template.category).toLowerCase()} template. Meta only allows promotional content in marketing templates.
            </p>
          ) : null}

          {shape && hasMediaHeader(shape) ? (
            <Field label={`Header ${shape.headerFormat.toLowerCase()} URL`} hint="A public https link. JPEG or PNG for images.">
              <input className={fieldCls} value={form.headerMediaUrl} onChange={(e) => set({ headerMediaUrl: e.target.value })} placeholder="https://…/drop07.jpg" />
            </Field>
          ) : null}

          {shape?.bodyVars.map((varName, i) => {
            const p = form.params[i] || { source: "static", value: "" };
            return (
              <div key={varName} className="grid gap-2 sm:grid-cols-[200px_1fr]">
                <Field label={`Variable {{${varName}}}`}>
                  <SelectBox label={`Variable ${varName} source`} value={p.source} onChange={(v) => setParam(i, { source: v })} options={SOURCE_OPTIONS} />
                </Field>
                {p.source === "static" ? (
                  <Field label="Text">
                    <input className={fieldCls} value={p.value || ""} maxLength={1024} onChange={(e) => setParam(i, { value: e.target.value })} />
                  </Field>
                ) : null}
              </div>
            );
          })}

          {shape?.urlButton ? (
            <Field label={`Button "${shape.urlButton.text}" URL ending`} hint={`Fills {{1}} in ${shape.urlButton.url}`}>
              <input className={fieldCls} value={form.buttonParam} onChange={(e) => set({ buttonParam: e.target.value })} placeholder="collections/drop-07" />
            </Field>
          ) : null}
        </Section>

        <Section
          title="Audience"
          description="Customers with a phone number who haven't opted out. Each number gets one message."
        >
          <div className="grid gap-3 sm:grid-cols-[1fr_140px]">
            <Field label="Who">
              <SelectBox
                label="Audience"
                value={form.audience.segment}
                onChange={(v) => set({ audience: { ...form.audience, segment: v } })}
                options={AUDIENCE_SEGMENTS.map((s) => ({ value: s.value, label: s.label.replace("{days}", "N") }))}
              />
            </Field>
            {segment.needsDays ? (
              <Field label="N (days)">
                <input
                  type="number"
                  min={1}
                  max={3650}
                  className={fieldCls}
                  value={form.audience.days}
                  onChange={(e) => set({ audience: { ...form.audience, days: Number(e.target.value) || 1 } })}
                />
              </Field>
            ) : null}
          </div>
          <p className="text-[13px]">
            {audienceCount === null ? "Counting…" : `${audienceCount.toLocaleString("en-IN")} recipients`}
          </p>
          {tier && audienceCount > tier ? (
            <p className="text-[12px] text-destructive">
              Your number can message {tier.toLocaleString("en-IN")} customers a day. Messages past that limit will fail; split the
              audience or wait for Meta to raise your tier.
            </p>
          ) : null}
        </Section>

        <div className="flex flex-wrap items-center gap-2">
          <button type="button" className={primaryBtn} disabled={saving || problems.length > 0} onClick={save}>
            {saving ? "Saving…" : campaign?._id ? "Save changes" : "Save draft"}
          </button>
          {footer}
        </div>
        {problems.length ? (
          <ul className="list-disc pl-5 text-[12px] text-muted-foreground">
            {problems.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ul>
        ) : null}
      </div>

      <aside className="space-y-6">
        <Section title="Preview">
          {shape ? (
            <TemplatePreview shape={shape} body={renderPreview(shape, form.params)} headerMediaUrl={form.headerMediaUrl} />
          ) : (
            <p className="text-[13px] text-muted-foreground">Choose a template to preview it.</p>
          )}
        </Section>
        <Section title="Send a test" description="Customer variables use “Asha Rao”.">
          <input className={fieldCls} value={testPhone} onChange={(e) => setTestPhone(e.target.value)} placeholder="+91 98765 43210" />
          <button type="button" className={softBtn} disabled={testing || !testPhone || problems.length > 0} onClick={sendTest}>
            <Send className="size-3.5" /> {testing ? "Sending…" : "Send test"}
          </button>
        </Section>
      </aside>
    </div>
  );
}
