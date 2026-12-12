import PolicyPageView, { policyMetadata } from "@/components/storefront/PolicyPageView";

// Content is edited under Admin → Settings → Policies.

export function generateMetadata() {
  return policyMetadata("terms-and-conditions");
}

export default function TermsPage() {
  return <PolicyPageView slug="terms-and-conditions" />;
}
