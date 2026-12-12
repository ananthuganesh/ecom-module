import { getInternalApiBase } from "@/lib/siteUrl";
import { POLICY_CACHE_TAG } from "@/lib/policyPages";

/**
 * Published policy pages without content ({ slug, title, path, showInFooter }),
 * for the footer and sitemap. null when the API can't be reached, so callers
 * fall back to the built-in links.
 */
export async function fetchPolicyLinks({ revalidate = 3600 } = {}) {
  try {
    const res = await fetch(`${getInternalApiBase()}/api/policies`, {
      next: { revalidate, tags: [POLICY_CACHE_TAG] },
      headers: { Accept: "application/json" },
    });
    if (!res.ok) return null;
    const data = await res.json();
    return Array.isArray(data?.pages) ? data.pages : null;
  } catch (err) {
    console.error("fetchPolicyLinks failed", err);
    return null;
  }
}

/** { page } | { notFound: true } | { error: true } */
export async function fetchPolicyPage(slug, { revalidate = 300 } = {}) {
  try {
    const res = await fetch(
      `${getInternalApiBase()}/api/policies/${encodeURIComponent(String(slug || ""))}`,
      {
        next: { revalidate, tags: [POLICY_CACHE_TAG] },
        headers: { Accept: "application/json" },
      }
    );
    if (res.status === 404) return { notFound: true };
    if (!res.ok) return { error: true };
    return { page: await res.json() };
  } catch (err) {
    console.error(`fetchPolicyPage(${slug}) failed`, err);
    return { error: true };
  }
}
