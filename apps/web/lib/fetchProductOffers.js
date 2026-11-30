import { getInternalApiBase } from "@/lib/siteUrl";

/** Cache tag busted by /storefront/revalidate after discount edits. */
export const OFFERS_CACHE_TAG = "store-offers";

/**
 * "Active offers" for a product page, fetched on the server so the section is in
 * the first paint instead of popping in above the buy buttons.
 *
 * Returns the offers array (possibly empty), or `null` when the API could not
 * answer, so the client knows to fetch them itself.
 */
export async function fetchProductOffers(productId) {
  const id = String(productId || "").trim();
  if (!id) return [];
  try {
    const res = await fetch(`${getInternalApiBase()}/api/coupons/product/${encodeURIComponent(id)}`, {
      // Short TTL: a discount's start/end time passes without any admin edit.
      next: { revalidate: 60, tags: [OFFERS_CACHE_TAG] },
      headers: { Accept: "application/json" },
    });
    if (!res.ok) return null;
    const data = await res.json();
    return Array.isArray(data) ? data : [];
  } catch {
    return null;
  }
}
