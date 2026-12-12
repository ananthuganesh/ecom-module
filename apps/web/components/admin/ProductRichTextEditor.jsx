"use client";

import { useEffect, useMemo } from "react";
import { EditorContent, useEditor } from "@tiptap/react";
import StarterKit from "@tiptap/starter-kit";
import Underline from "@tiptap/extension-underline";
import TextAlign from "@tiptap/extension-text-align";
import Link from "@tiptap/extension-link";
import Placeholder from "@tiptap/extension-placeholder";
import {
  AlignCenter,
  AlignLeft,
  AlignRight,
  Bold,
  ExternalLink as LinkIcon,
  Italic,
  List,
  ListOrdered,
  Underline as UnderlineIcon,
} from "@/components/icons";
import { cn } from "@/lib/utils";

function looksLikeHtml(value) {
  return /<\/?[a-z][\s\S]*>/i.test(String(value || ""));
}

function toEditorHtml(value) {
  const raw = String(value ?? "");
  if (!raw.trim()) return "";
  if (looksLikeHtml(raw)) return raw;
  return `<p>${raw
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/\n/g, "<br>")}</p>`;
}

function ToolbarButton({ active, disabled, onClick, label, children }) {
  return (
    <button
      type="button"
      title={label}
      aria-label={label}
      aria-pressed={!!active}
      disabled={disabled}
      onMouseDown={(e) => e.preventDefault()}
      onClick={onClick}
      className={cn(
        "inline-flex h-7 min-w-7 items-center justify-center rounded-md px-1.5 text-(--p-color-text) hover:bg-(--p-color-bg-fill) disabled:opacity-40",
        active && "bg-(--p-color-button-bg-fill)"
      )}
    >
      {children}
    </button>
  );
}

function promptForLink(editor) {
  const current = editor.getAttributes("link").href || "";
  const input = window.prompt("Link URL (https://…, /page, mailto: or tel:)", current);
  if (input === null) return;
  const href = input.trim();
  if (!href) {
    editor.chain().focus().extendMarkRange("link").unsetLink().run();
    return;
  }
  if (!/^(https?:\/\/|mailto:|tel:|\/(?!\/))/i.test(href)) {
    window.alert("Use a link starting with https://, /, mailto: or tel:");
    return;
  }
  editor.chain().focus().extendMarkRange("link").setLink({ href }).run();
}

/**
 * Rich text for admin-authored HTML (the API sanitises it again on save).
 * Product descriptions use the defaults; policy pages turn on headings and links.
 */
export default function ProductRichTextEditor({
  value = "",
  onChange,
  placeholder = "Describe this product",
  headingLevels = [1, 2, 3],
  showHeadings = false,
  showLinks = false,
  minHeightClass = "min-h-[9rem]",
}) {
  const levelsKey = headingLevels.join(",");
  const extensions = useMemo(
    () => [
      StarterKit.configure({
        heading: { levels: levelsKey.split(",").map(Number) },
        // StarterKit v3 bundles these; they are added (configured) below.
        link: false,
        underline: false,
      }),
      Underline,
      TextAlign.configure({ types: ["heading", "paragraph"] }),
      Link.configure({
        openOnClick: false,
        HTMLAttributes: { rel: "noopener noreferrer", target: "_blank" },
      }),
      Placeholder.configure({ placeholder }),
    ],
    [placeholder, levelsKey]
  );

  const editor = useEditor({
    extensions,
    content: toEditorHtml(value),
    immediatelyRender: false,
    editorProps: {
      attributes: {
        class:
          `admin-rte-content ${minHeightClass} px-3 py-2 text-[13px] leading-5 text-(--p-color-text) outline-none focus:outline-none`,
      },
    },
    onUpdate: ({ editor: ed }) => {
      const html = ed.isEmpty ? "" : ed.getHTML();
      onChange?.(html);
    },
  });

  useEffect(() => {
    if (!editor) return;
    const next = toEditorHtml(value);
    const current = editor.isEmpty ? "" : editor.getHTML();
    if (next === current) return;
    if (!value && editor.isEmpty) return;
    // Avoid clobbering while typing the same normalized content
    if (next.replace(/\s+/g, "") === current.replace(/\s+/g, "")) return;
    editor.commands.setContent(next || "", { emitUpdate: false });
  }, [value, editor]);

  if (!editor) {
    return (
      <div className="min-h-[11rem] rounded-lg border border-(--p-color-border) bg-white" />
    );
  }

  return (
    <div className="admin-rte overflow-hidden rounded-lg border border-(--p-color-border) bg-white">
      <div className="flex flex-wrap items-center gap-0.5 border-b border-(--p-color-border) bg-(--p-color-bg-surface-secondary) px-1.5 py-1">
        {showHeadings ? (
          <>
            {headingLevels.map((level) => (
              <ToolbarButton
                key={level}
                label={`Heading ${level}`}
                active={editor.isActive("heading", { level })}
                onClick={() => editor.chain().focus().toggleHeading({ level }).run()}
              >
                <span className="text-[11px] font-semibold">H{level}</span>
              </ToolbarButton>
            ))}
            <span className="mx-1 h-4 w-px bg-(--p-color-button-bg-fill)" />
          </>
        ) : null}
        <ToolbarButton
          label="Bold"
          active={editor.isActive("bold")}
          onClick={() => editor.chain().focus().toggleBold().run()}
        >
          <Bold className="h-3.5 w-3.5" />
        </ToolbarButton>
        <ToolbarButton
          label="Italic"
          active={editor.isActive("italic")}
          onClick={() => editor.chain().focus().toggleItalic().run()}
        >
          <Italic className="h-3.5 w-3.5" />
        </ToolbarButton>
        <ToolbarButton
          label="Underline"
          active={editor.isActive("underline")}
          onClick={() => editor.chain().focus().toggleUnderline().run()}
        >
          <UnderlineIcon className="h-3.5 w-3.5" />
        </ToolbarButton>

        <span className="mx-1 h-4 w-px bg-(--p-color-button-bg-fill)" />

        <ToolbarButton
          label="Align left"
          active={editor.isActive({ textAlign: "left" })}
          onClick={() => editor.chain().focus().setTextAlign("left").run()}
        >
          <AlignLeft className="h-3.5 w-3.5" />
        </ToolbarButton>
        <ToolbarButton
          label="Align centre"
          active={editor.isActive({ textAlign: "center" })}
          onClick={() => editor.chain().focus().setTextAlign("center").run()}
        >
          <AlignCenter className="h-3.5 w-3.5" />
        </ToolbarButton>
        <ToolbarButton
          label="Align right"
          active={editor.isActive({ textAlign: "right" })}
          onClick={() => editor.chain().focus().setTextAlign("right").run()}
        >
          <AlignRight className="h-3.5 w-3.5" />
        </ToolbarButton>

        <span className="mx-1 h-4 w-px bg-(--p-color-button-bg-fill)" />

        <ToolbarButton
          label="Bulleted list"
          active={editor.isActive("bulletList")}
          onClick={() => editor.chain().focus().toggleBulletList().run()}
        >
          <List className="h-3.5 w-3.5" />
        </ToolbarButton>
        <ToolbarButton
          label="Numbered list"
          active={editor.isActive("orderedList")}
          onClick={() => editor.chain().focus().toggleOrderedList().run()}
        >
          <ListOrdered className="h-3.5 w-3.5" />
        </ToolbarButton>
        {showLinks ? (
          <>
            <span className="mx-1 h-4 w-px bg-(--p-color-button-bg-fill)" />
            <ToolbarButton
              label={editor.isActive("link") ? "Edit link" : "Add link"}
              active={editor.isActive("link")}
              onClick={() => promptForLink(editor)}
            >
              <LinkIcon className="h-3.5 w-3.5" />
            </ToolbarButton>
          </>
        ) : null}
      </div>

      <EditorContent editor={editor} />
    </div>
  );
}
