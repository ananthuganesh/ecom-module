"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { toast } from "sonner";
import { adminPolicyService } from "@/api";
import { Badge } from "@/components/ui/badge";
import { ChevronRight, Plus } from "@/components/icons";
import { formatPolicyDate } from "@/lib/policyPages";
import { userErrorMessage } from "@/lib/userMessage";

function statusBadges(page) {
  const badges = [];
  if (!page.published) badges.push({ label: "Draft", variant: "secondary" });
  if (page.builtIn && !page.customized) badges.push({ label: "Default text", variant: "outline" });
  if (page.published && !page.showInFooter) badges.push({ label: "Not in footer", variant: "outline" });
  return badges;
}

export default function PoliciesSettingsPage() {
  const [pages, setPages] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let mounted = true;
    adminPolicyService
      .list()
      .then((list) => mounted && setPages(list))
      .catch((err) => toast.error(userErrorMessage(err, "Couldn’t load policy pages")))
      .finally(() => mounted && setLoading(false));
    return () => {
      mounted = false;
    };
  }, []);

  return (
    <div className="w-full">
      <div className="mb-6 flex items-start justify-between gap-3">
        <div>
          <h1 className="admin-page-title text-[1.25rem] font-semibold leading-6 tracking-[-0.00833em] text-(--p-color-text)">
            Policies
          </h1>
          <p className="mt-1 text-[13px] text-muted-foreground">
            Store policy pages, linked from the footer. Edit the built-in ones or add your own.
          </p>
        </div>
        <Link
          href="/admin/settings/policies/new"
          className="inline-flex h-8 shrink-0 cursor-pointer items-center gap-1.5 rounded-[6px] bg-primary px-3.5 text-[13px] font-medium text-primary-foreground"
        >
          <Plus className="h-3.5 w-3.5" /> Add page
        </Link>
      </div>

      <div className="admin-surface overflow-hidden rounded-xl bg-card text-card-foreground">
        {loading ? (
          <div className="flex justify-center py-16">
            <div className="h-8 w-8 animate-spin rounded-full border-2 border-primary border-t-transparent" />
          </div>
        ) : (
          <ul>
            {pages.map((page) => (
              <li key={page.slug} className="border-b border-border last:border-b-0">
                <Link
                  href={`/admin/settings/policies/${page.slug}`}
                  className="flex items-center gap-3 px-4 py-3 hover:bg-muted/80"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-[13px] font-medium text-foreground">{page.title}</span>
                      {statusBadges(page).map((b) => (
                        <Badge key={b.label} variant={b.variant}>
                          {b.label}
                        </Badge>
                      ))}
                    </div>
                    <div className="mt-0.5 truncate text-[12px] text-muted-foreground">
                      {page.path}
                      {page.updatedAt ? ` · Updated ${formatPolicyDate(page.updatedAt)}` : ""}
                    </div>
                  </div>
                  <ChevronRight className="h-4 w-4 shrink-0 text-muted-foreground" />
                </Link>
              </li>
            ))}
            {pages.length === 0 ? (
              <li className="px-4 py-12 text-center text-[13px] text-muted-foreground">
                No policy pages yet.
              </li>
            ) : null}
          </ul>
        )}
      </div>
    </div>
  );
}
