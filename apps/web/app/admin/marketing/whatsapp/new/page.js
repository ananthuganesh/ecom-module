"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft } from "@/components/icons";
import CampaignEditor from "@/components/admin/whatsapp/CampaignEditor";

export default function NewWhatsappCampaignPage() {
  const router = useRouter();
  return (
    <div className="w-full space-y-5">
      <div className="flex items-center gap-2">
        <Link href="/admin/marketing/whatsapp" aria-label="Back to campaigns" className="rounded-md p-1 hover:bg-muted">
          <ArrowLeft className="size-4" />
        </Link>
        <h1 className="admin-page-title text-[1.25rem] font-semibold leading-6 tracking-[-0.00833em] text-(--p-color-text)">
          Create campaign
        </h1>
      </div>
      <CampaignEditor onSaved={(c) => router.replace(`/admin/marketing/whatsapp/${c._id}`)} />
    </div>
  );
}
