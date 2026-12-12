import PolicyPageView, { policyMetadata } from "@/components/storefront/PolicyPageView";

// Content is edited under Admin → Settings → Policies.

export function generateMetadata() {
  return policyMetadata("privacy-policy");
}

export default function PrivacyPolicyPage() {
  return <PolicyPageView slug="privacy-policy" />;
}
