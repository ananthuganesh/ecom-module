"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { toast } from "sonner";
import { adminPolicyService } from "@/api";
import ProductRichTextEditor from "@/components/admin/ProductRichTextEditor";
import { Button } from "@/components/ui/button";
import { ArrowLeft, ExternalLink, RotateCcw, Trash2 } from "@/components/icons";
import { bustStorefrontCatalogCache } from "@/lib/bustStorefrontCatalogCache";
import { formatPolicyDate, policyPath, slugifyPolicyHandle } from "@/lib/policyPages";
import { userErrorMessage } from "@/lib/userMessage";
import { useProductSaveBarStore } from "@/store/useProductSaveBarStore";

const EMPTY = {
  title: "",
  body: "",
  metaDescription: "",
  slug: "",
  showInFooter: true,
  published: true,
};
const FIELDS = Object.keys(EMPTY);
const META_MAX = 300;

const inputClass =
  "w-full h-10 px-3 bg-card border border-border text-[13px] font-medium focus:outline-none focus:border-ring transition-colors rounded-[6px] disabled:opacity-60";
const textareaClass =
  "w-full min-h-[88px] px-3 py-2 bg-card border border-border text-[13px] font-medium focus:outline-none focus:border-ring transition-colors rounded-[6px] resize-y";
const labelClass = "text-[13px] font-medium text-muted-foreground";

function toForm(page) {
  const next = { ...EMPTY };
  for (const key of FIELDS) {
    if (page?.[key] !== undefined && page?.[key] !== null) next[key] = page[key];
  }
  return next;
}

function signature(form) {
  return JSON.stringify(FIELDS.map((k) => form?.[k] ?? ""));
}

function Section({ title, children }) {
  return (
    <section className="admin-surface space-y-4 rounded-xl bg-card p-5 text-card-foreground">
      {title ? <h2 className="admin-card-heading">{title}</h2> : null}
      {children}
    </section>
  );
}

function Toggle({ label, hint, checked, disabled, onChange }) {
  return (
    <label className="flex cursor-pointer items-start gap-2.5 has-disabled:cursor-not-allowed">
      <input
        type="checkbox"
        className="mt-0.5 h-4 w-4 accent-black"
        checked={checked}
        disabled={disabled}
        onChange={(e) => onChange(e.target.checked)}
      />
      <span>
        <span className="block text-[13px] font-medium text-foreground">{label}</span>
        {hint ? <span className="block text-[12px] text-muted-foreground">{hint}</span> : null}
      </span>
    </label>
  );
}

export default function PolicyEditorPage() {
  const { slug: routeSlug } = useParams();
  const router = useRouter();
  const isNew = routeSlug === "new";

  const [form, setForm] = useState(EMPTY);
  const [snapshot, setSnapshot] = useState(isNew ? EMPTY : null);
  const [page, setPage] = useState(null);
  const [loading, setLoading] = useState(!isNew);
  const [saving, setSaving] = useState(false);
  const [slugTouched, setSlugTouched] = useState(false);

  const showSaveBar = useProductSaveBarStore((s) => s.show);
  const hideSaveBar = useProductSaveBarStore((s) => s.hide);
  const setSaveBarSaving = useProductSaveBarStore((s) => s.setSaving);
  const saveRef = useRef(null);
  const discardRef = useRef(null);

  const builtIn = Boolean(page?.builtIn);
  const dirty = useMemo(
    () => Boolean(snapshot) && signature(form) !== signature(snapshot),
    [form, snapshot]
  );

  useEffect(() => {
    if (isNew) return undefined;
    let mounted = true;
    adminPolicyService
      .get(routeSlug)
      .then((data) => {
        if (!mounted) return;
        const next = toForm(data);
        setPage(data);
        setForm(next);
        setSnapshot(next);
      })
      .catch((err) => {
        toast.error(userErrorMessage(err, "Couldn’t load this page"));
        router.replace("/admin/settings/policies");
      })
      .finally(() => mounted && setLoading(false));
    return () => {
      mounted = false;
    };
  }, [isNew, routeSlug, router]);

  const setField = (key, value) => setForm((prev) => ({ ...prev, [key]: value }));

  const onTitle = (value) => {
    setForm((prev) => ({
      ...prev,
      title: value,
      // New pages take their URL from the title until it is edited by hand.
      ...(isNew && !slugTouched ? { slug: slugifyPolicyHandle(value) } : {}),
    }));
  };

  const save = async () => {
    if (!form.title.trim()) {
      toast.error("Add a title");
      return;
    }
    if (!String(form.body || "").replace(/<[^>]*>/g, "").trim()) {
      toast.error("Add some content");
      return;
    }
    setSaving(true);
    try {
      const payload = {
        title: form.title.trim(),
        body: form.body,
        metaDescription: form.metaDescription,
        showInFooter: form.showInFooter,
        ...(builtIn ? {} : { published: form.published }),
        ...(builtIn ? {} : { slug: slugifyPolicyHandle(form.slug || form.title) }),
      };
      const saved = isNew
        ? await adminPolicyService.create(payload)
        : await adminPolicyService.update(routeSlug, payload);
      const next = toForm(saved);
      setPage(saved);
      setForm(next);
      setSnapshot(next);
      await bustStorefrontCatalogCache();
      toast.success(isNew ? "Page created" : "Page saved");
      if (saved.slug !== routeSlug) router.replace(`/admin/settings/policies/${saved.slug}`);
    } catch (err) {
      toast.error(userErrorMessage(err, "Couldn’t save this page"));
    } finally {
      setSaving(false);
    }
  };

  const removeOrReset = async () => {
    const question = builtIn
      ? "Reset this page to the default text? Your edits will be lost."
      : "Delete this page? It will disappear from the store and footer.";
    if (!window.confirm(question)) return;
    setSaving(true);
    try {
      const result = await adminPolicyService.remove(routeSlug);
      await bustStorefrontCatalogCache();
      if (result?.page) {
        const next = toForm(result.page);
        setPage(result.page);
        setForm(next);
        setSnapshot(next);
        toast.success("Reset to the default text");
      } else {
        setSnapshot(form); // nothing unsaved to warn about
        toast.success("Page deleted");
        router.push("/admin/settings/policies");
      }
    } catch (err) {
      toast.error(userErrorMessage(err, builtIn ? "Couldn’t reset this page" : "Couldn’t delete this page"));
    } finally {
      setSaving(false);
    }
  };

  saveRef.current = () => void save();
  discardRef.current = () => snapshot && setForm({ ...snapshot });

  useEffect(() => {
    if (!dirty) {
      hideSaveBar();
      return undefined;
    }
    showSaveBar({
      saving,
      onSave: () => saveRef.current?.(),
      onDiscard: () => discardRef.current?.(),
    });
    return () => hideSaveBar();
  }, [dirty, saving, hideSaveBar, showSaveBar]);

  useEffect(() => {
    setSaveBarSaving(saving);
  }, [saving, setSaveBarSaving]);

  useEffect(() => {
    if (!dirty) return undefined;
    const onBeforeUnload = (event) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", onBeforeUnload);
    return () => window.removeEventListener("beforeunload", onBeforeUnload);
  }, [dirty]);

  if (loading) {
    return (
      <div className="flex min-h-[40vh] items-center justify-center">
        <div className="h-8 w-8 animate-spin rounded-full border-2 border-primary border-t-transparent" />
      </div>
    );
  }

  const handle = slugifyPolicyHandle(form.slug || form.title);
  const livePath = page?.path || policyPath(routeSlug);
  const updated = formatPolicyDate(page?.updatedAt);

  return (
    <div className="w-full">
      <div className="mb-6 flex items-start justify-between gap-3">
        <div className="flex min-w-0 items-start gap-2">
          <Link
            href="/admin/settings/policies"
            aria-label="Back to policies"
            className="mt-0.5 inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md hover:bg-muted"
          >
            <ArrowLeft className="h-4 w-4" />
          </Link>
          <div className="min-w-0">
            <h1 className="admin-page-title truncate text-[1.25rem] font-semibold leading-6 tracking-[-0.00833em] text-(--p-color-text)">
              {isNew ? "Add page" : page?.title || "Policy"}
            </h1>
            {!isNew ? (
              <p className="mt-1 text-[12px] text-muted-foreground">
                {builtIn && !page?.customized
                  ? "Showing the default text. Save to make it yours."
                  : updated
                    ? `Last updated ${updated}`
                    : null}
              </p>
            ) : null}
          </div>
        </div>
        {!isNew && page?.published ? (
          <a
            href={livePath}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-[6px] border border-border bg-card px-3 text-[13px] font-medium text-foreground hover:bg-muted"
          >
            <ExternalLink className="h-3.5 w-3.5" /> View page
          </a>
        ) : null}
      </div>

      <div className="space-y-4">
        <Section>
          <div className="space-y-1.5">
            <label className={labelClass} htmlFor="policy-title">
              Title
            </label>
            <input
              id="policy-title"
              className={inputClass}
              value={form.title}
              maxLength={120}
              onChange={(e) => onTitle(e.target.value)}
              placeholder="e.g. Cancellation Policy"
              disabled={saving}
            />
          </div>
          <div className="space-y-1.5">
            <span className={labelClass}>Content</span>
            <ProductRichTextEditor
              value={form.body}
              onChange={(html) => setField("body", html)}
              placeholder="Write the policy. Use H2 for sections and H3 for sub-sections."
              headingLevels={[2, 3]}
              showHeadings
              showLinks
              minHeightClass="min-h-[24rem]"
            />
          </div>
        </Section>

        <Section title="Visibility">
          <Toggle
            label="Published"
            hint={
              builtIn
                ? "Built-in policy pages are always live; payment providers check for them."
                : "Drafts are only visible here in admin."
            }
            checked={builtIn ? true : form.published}
            disabled={builtIn || saving}
            onChange={(v) => setField("published", v)}
          />
          <Toggle
            label="Show in footer"
            hint="Listed under Policies in the store footer."
            checked={form.showInFooter}
            disabled={saving}
            onChange={(v) => setField("showInFooter", v)}
          />
        </Section>

        <Section title="Search engine listing">
          <div className="space-y-1.5">
            <label className={labelClass} htmlFor="policy-meta">
              Meta description
            </label>
            <textarea
              id="policy-meta"
              className={textareaClass}
              value={form.metaDescription}
              maxLength={META_MAX}
              onChange={(e) => setField("metaDescription", e.target.value)}
              placeholder="Short summary for search results. Left empty, the start of the page is used."
              disabled={saving}
            />
            <p className="flex justify-between text-[12px] text-muted-foreground">
              <span>Recommended: 150–160 characters</span>
              <span className="tabular-nums">
                {form.metaDescription.length}/{META_MAX}
              </span>
            </p>
          </div>
          <div className="space-y-1.5">
            <label className={labelClass} htmlFor="policy-handle">
              URL
            </label>
            {builtIn ? (
              <p className="text-[13px] text-foreground">
                {livePath}{" "}
                <span className="text-muted-foreground">(built-in pages keep their address)</span>
              </p>
            ) : (
              <>
                <div className="flex items-center overflow-hidden rounded-[6px] border border-border bg-card focus-within:border-ring">
                  <span className="pl-3 text-[13px] text-muted-foreground">/policies/</span>
                  <input
                    id="policy-handle"
                    className="h-10 min-w-0 flex-1 bg-transparent pr-3 text-[13px] font-medium focus:outline-none"
                    value={form.slug}
                    maxLength={80}
                    onChange={(e) => {
                      setSlugTouched(true);
                      setField("slug", e.target.value);
                    }}
                    onBlur={() => setField("slug", slugifyPolicyHandle(form.slug || form.title))}
                    placeholder={handle || "cancellation-policy"}
                    disabled={saving}
                  />
                </div>
                {!isNew && snapshot && handle !== snapshot.slug ? (
                  <p className="text-[12px] text-muted-foreground">
                    Links to /policies/{snapshot.slug} will stop working after you save.
                  </p>
                ) : null}
              </>
            )}
          </div>
        </Section>

        {isNew ? (
          <div className="flex justify-end">
            <Button type="button" size="lg" className="h-8" onClick={save} disabled={saving}>
              Create page
            </Button>
          </div>
        ) : builtIn && !page?.customized ? null : (
          <div className="flex justify-start">
            <Button
              type="button"
              variant="outline"
              size="lg"
              className="h-8 text-destructive"
              onClick={removeOrReset}
              disabled={saving}
            >
              {builtIn ? <RotateCcw className="h-3.5 w-3.5" /> : <Trash2 className="h-3.5 w-3.5" />}
              {builtIn ? "Reset to default text" : "Delete page"}
            </Button>
          </div>
        )}
      </div>
    </div>
  );
}
