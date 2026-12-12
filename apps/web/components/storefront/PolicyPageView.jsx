import Link from "next/link";
import { notFound } from "next/navigation";
import { connection } from "next/server";
import PolicyLayout from "@/components/storefront/PolicyLayout";
import { fetchPolicyPage } from "@/lib/fetchPolicyPages";
import {
  BUILT_IN_POLICY_LINKS,
  formatPolicyDate,
  policyExcerpt,
  policyPath,
} from "@/lib/policyPages";
import { canonicalUrl } from "@/lib/siteUrl";

function builtInTitle(slug) {
  return BUILT_IN_POLICY_LINKS.find((p) => p.slug === slug)?.title || "Policy";
}

export async function policyMetadata(slug) {
  await connection();
  const result = await fetchPolicyPage(slug);
  if (result.notFound) return { title: "Page not found" };
  const page = result.page;
  const title = page?.title || builtInTitle(slug);
  const description =
    String(page?.metaDescription || "").trim() || policyExcerpt(page?.body) || undefined;
  return {
    title,
    description,
    alternates: { canonical: canonicalUrl(page?.path || policyPath(slug)) },
  };
}

/**
 * A policy page edited under Settings → Policies. The body is HTML the API
 * has already sanitised (services/html_sanitize allowlist).
 *
 * Rendered per request, not at build: images are built where the API isn't
 * reachable, and a prerender would bake in the "couldn't load" fallback. The
 * API response itself is cached (fetchPolicyPage) and busted on admin saves.
 */
export default async function PolicyPageView({ slug }) {
  await connection();
  const result = await fetchPolicyPage(slug);
  if (result.notFound) notFound();

  if (result.error) {
    // Rare: the API is down. Nothing is cached, so the next request tries again.
    return (
      <PolicyLayout title={builtInTitle(slug)}>
        <p>
          This page couldn’t load right now. Please refresh in a moment, or{" "}
          <Link href="/contact">contact us</Link> for a copy.
        </p>
      </PolicyLayout>
    );
  }

  const { page } = result;
  const updatedAt = formatPolicyDate(page.updatedAt);
  return (
    <PolicyLayout title={page.title} {...(updatedAt ? { updatedAt } : {})}>
      <div dangerouslySetInnerHTML={{ __html: page.body || "" }} />
    </PolicyLayout>
  );
}
