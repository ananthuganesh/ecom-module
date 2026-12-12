/**
 * Policy pages edited under Settings → Policies (API: /api/policies).
 *
 * The three built-in pages keep their long-standing URLs; pages added in admin
 * live at /policies/<slug>. Pure helpers here so node --test can cover them.
 */

export const POLICY_CACHE_TAG = "store-policies";

// Footer/sitemap fallback when the API can't be reached.
export const BUILT_IN_POLICY_LINKS = [
  { slug: "privacy-policy", title: "Privacy Policy", path: "/privacy-policy", showInFooter: true },
  {
    slug: "terms-and-conditions",
    title: "Terms and Conditions",
    path: "/terms-and-conditions",
    showInFooter: true,
  },
  { slug: "return-refund", title: "Returns & Shipping", path: "/return-refund", showInFooter: true },
];

export const BUILT_IN_POLICY_SLUGS = new Set(BUILT_IN_POLICY_LINKS.map((p) => p.slug));

/** Only site-relative paths: links come from the API and render in the footer. */
export function isSafePolicyPath(path) {
  const p = String(path || "");
  return p.startsWith("/") && !p.startsWith("//");
}

/** Footer links from the API's list, or the built-ins when the list is missing. */
export function footerPolicyLinks(pages) {
  const list = Array.isArray(pages) ? pages : BUILT_IN_POLICY_LINKS;
  return list
    .filter((p) => p && p.showInFooter !== false && p.title && isSafePolicyPath(p.path))
    .map((p) => ({ title: String(p.title), path: String(p.path) }));
}

export function policyPath(slug) {
  const s = String(slug || "");
  const builtIn = BUILT_IN_POLICY_LINKS.find((p) => p.slug === s);
  return builtIn ? builtIn.path : `/policies/${s}`;
}

/** Same rule as the API's slugify, for the admin's URL preview. */
export function slugifyPolicyHandle(value) {
  return String(value || "")
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 80)
    .replace(/-+$/g, "");
}

/**
 * "December 12, 2026", or null for a missing/invalid date. The API sends naive
 * UTC timestamps ("2026-12-11T20:00:00"), so one without a zone is read as UTC.
 */
export function formatPolicyDate(value) {
  if (!value) return null;
  const raw = String(value);
  const hasZone = /([zZ]|[+-]\d{2}:?\d{2})$/.test(raw);
  const d = new Date(/T\d/.test(raw) && !hasZone ? `${raw}Z` : raw);
  if (Number.isNaN(d.getTime())) return null;
  return d.toLocaleDateString("en-US", { year: "numeric", month: "long", day: "numeric", timeZone: "Asia/Kolkata" });
}

/** Plain-text excerpt of page HTML, for a meta description fallback. */
export function policyExcerpt(html, max = 160) {
  const text = String(html || "")
    .replace(/<[^>]*>/g, " ")
    .replace(/&nbsp;/g, " ")
    .replace(/&amp;/g, "&")
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
    .replace(/\s+/g, " ")
    .trim();
  if (text.length <= max) return text;
  return `${text.slice(0, max - 1).replace(/\s+\S*$/, "")}…`;
}
