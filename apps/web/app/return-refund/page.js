import PolicyPageView, { policyMetadata } from "@/components/storefront/PolicyPageView";

// Content is edited under Admin → Settings → Policies.

export function generateMetadata() {
  return policyMetadata("return-refund");
}

export default function ReturnsAndShippingPage() {
  return <PolicyPageView slug="return-refund" />;
}
