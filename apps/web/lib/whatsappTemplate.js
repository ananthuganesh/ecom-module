/**
 * WhatsApp template helpers for the admin (campaign builder, previews, statuses).
 * Mirrors apps/api/app/services/whatsapp.py `template_shape` so the form asks for
 * exactly the variables the API will send.
 */

const POSITIONAL = /\{\{\s*(\d+)\s*\}\}/g;
const NAMED = /\{\{\s*([a-z_][a-z0-9_]*)\s*\}\}/g;

function vars(text, named) {
  const seen = [];
  const re = named ? NAMED : POSITIONAL;
  for (const m of String(text || "").matchAll(re)) {
    if (!seen.includes(m[1])) seen.push(m[1]);
  }
  if (!named) seen.sort((a, b) => Number(a) - Number(b));
  return seen;
}

/** What a synced Meta template expects from a send. */
export function templateShape(template) {
  const named = String(template?.parameter_format || "").toUpperCase() === "NAMED";
  const shape = {
    named,
    headerFormat: null,
    headerText: "",
    headerVars: [],
    bodyText: "",
    bodyVars: [],
    footerText: "",
    buttons: [],
    urlButton: null,
  };
  for (const comp of template?.components || []) {
    const type = String(comp?.type || "").toUpperCase();
    if (type === "HEADER") {
      shape.headerFormat = String(comp.format || "TEXT").toUpperCase();
      shape.headerText = comp.text || "";
      shape.headerVars = vars(comp.text, named);
    } else if (type === "BODY") {
      shape.bodyText = comp.text || "";
      shape.bodyVars = vars(comp.text, named);
    } else if (type === "FOOTER") {
      shape.footerText = comp.text || "";
    } else if (type === "BUTTONS") {
      (comp.buttons || []).forEach((button, index) => {
        const kind = String(button?.type || "").toUpperCase();
        shape.buttons.push({ type: kind, text: button?.text || "", url: button?.url || "" });
        if (!shape.urlButton && kind === "URL" && String(button?.url || "").includes("{{")) {
          shape.urlButton = { index, url: button.url, text: button.text || "" };
        }
      });
    }
  }
  return shape;
}

export function hasMediaHeader(shape) {
  return ["IMAGE", "VIDEO", "DOCUMENT"].includes(shape?.headerFormat);
}

/** Stable select value for a template (names repeat across languages). */
export function templateKey(template) {
  return `${template?.name || ""}|${template?.language || ""}`;
}

export function parseTemplateKey(key) {
  const [name = "", language = ""] = String(key || "").split("|");
  return { name, language };
}

/** Approved templates, marketing first, for the campaign picker. */
export function approvedTemplates(items) {
  return (items || [])
    .filter((t) => String(t?.status || "").toUpperCase() === "APPROVED")
    .sort((a, b) => {
      const am = String(a.category).toUpperCase() === "MARKETING" ? 0 : 1;
      const bm = String(b.category).toUpperCase() === "MARKETING" ? 0 : 1;
      return am - bm || String(a.name).localeCompare(String(b.name));
    });
}

/** Campaign `params` sized to the template body: keeps existing choices, defaults the first to first name. */
export function paramsForTemplate(shape, current = []) {
  return (shape?.bodyVars || []).map((name, i) => {
    const existing = current[i];
    if (existing && ["firstName", "name", "static"].includes(existing.source)) {
      return { source: existing.source, value: existing.value || "" };
    }
    return i === 0 ? { source: "firstName", value: "" } : { source: "static", value: "" };
  });
}

/** Which params still need a value before the campaign can be sent. */
export function missingParams(params) {
  return (params || [])
    .map((p, i) => (p.source === "static" && !String(p.value || "").trim() ? i : -1))
    .filter((i) => i >= 0);
}

function sampleValue(param, sampleName) {
  if (param?.source === "firstName") return String(sampleName || "Asha").split(/\s+/)[0];
  if (param?.source === "name") return sampleName || "Asha Rao";
  return String(param?.value || "").trim();
}

/** Body text with each variable filled from the campaign params (or left as {{n}}). */
export function renderPreview(shape, params = [], { sampleName } = {}) {
  const names = shape?.bodyVars || [];
  const re = shape?.named ? NAMED : POSITIONAL;
  return String(shape?.bodyText || "").replace(re, (whole, key) => {
    const i = names.indexOf(key);
    const value = i >= 0 ? sampleValue(params[i], sampleName) : "";
    return value || whole;
  });
}

const STATUS_META = {
  queued: { label: "Queued", tone: "neutral" },
  sent: { label: "Sent", tone: "info" },
  delivered: { label: "Delivered", tone: "success" },
  read: { label: "Read", tone: "success" },
  failed: { label: "Failed", tone: "danger" },
  cancelled: { label: "Cancelled", tone: "neutral" },
  received: { label: "Received", tone: "info" },
  skipped: { label: "Skipped", tone: "neutral" },
};

export function messageStatusMeta(status) {
  const key = String(status || "").toLowerCase();
  return STATUS_META[key] || { label: key ? key[0].toUpperCase() + key.slice(1) : "Not sent", tone: "neutral" };
}

const CAMPAIGN_STATUS = {
  draft: { label: "Draft", tone: "neutral" },
  scheduled: { label: "Scheduled", tone: "info" },
  sending: { label: "Sending", tone: "warning" },
  completed: { label: "Completed", tone: "success" },
  cancelled: { label: "Cancelled", tone: "danger" },
};

export function campaignStatusMeta(status) {
  return CAMPAIGN_STATUS[String(status || "").toLowerCase()] || CAMPAIGN_STATUS.draft;
}

function pct(part, whole) {
  return whole > 0 ? Math.round((part / whole) * 1000) / 10 : 0;
}

/** Funnel numbers for a campaign: rates are of messages accepted by WhatsApp. */
export function campaignFunnel(counts = {}) {
  const total = Number(counts.total || 0);
  const sent = Number(counts.sent || 0);
  const delivered = Number(counts.delivered || 0);
  const read = Number(counts.read || 0);
  const failed = Number(counts.failed || 0);
  return {
    total,
    sent,
    delivered,
    read,
    failed,
    deliveredRate: pct(delivered, sent),
    readRate: pct(read, sent),
  };
}

export const AUDIENCE_SEGMENTS = [
  { value: "all", label: "All subscribed customers", needsDays: false },
  { value: "ordered", label: "Customers who have ordered", needsDays: false },
  { value: "never_ordered", label: "Customers who never ordered", needsDays: false },
  { value: "ordered_within_days", label: "Ordered in the last {days} days", needsDays: true },
  { value: "inactive_days", label: "No order in the last {days} days", needsDays: true },
];

export function audienceLabel(audience) {
  const seg = AUDIENCE_SEGMENTS.find((s) => s.value === audience?.segment) || AUDIENCE_SEGMENTS[0];
  if (!seg.needsDays) return seg.label;
  return seg.label.replace("{days}", String(audience?.days || 30));
}

/** Unique customers the number may message per 24 h ("TIER_1K" → 1000); null when unknown/unlimited. */
export function tierLimit(tier) {
  const m = /^TIER_(\d+)(K)?$/i.exec(String(tier || "").trim());
  if (!m) return null;
  return Number(m[1]) * (m[2] ? 1000 : 1);
}

/** Resolve campaign params for a test send to one person. */
export function testParams(params, sampleName = "Asha Rao") {
  return (params || []).map((p) => sampleValue(p, sampleName) || "-");
}
