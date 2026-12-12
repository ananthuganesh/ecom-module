import { permanentRedirect } from "next/navigation";
import PolicyPageView, { policyMetadata } from "@/components/storefront/PolicyPageView";
import { BUILT_IN_POLICY_SLUGS, policyPath } from "@/lib/policyPages";

// Pages added under Admin → Settings → Policies.

export async function generateMetadata({ params }) {
  const { slug } = await params;
  return policyMetadata(slug);
}

export default async function CustomPolicyPage({ params }) {
  const { slug } = await params;
  // Built-in pages keep their original URLs.
  if (BUILT_IN_POLICY_SLUGS.has(slug)) permanentRedirect(policyPath(slug));
  return <PolicyPageView slug={slug} />;
}
