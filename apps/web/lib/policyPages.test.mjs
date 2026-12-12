import { describe, it } from "node:test";
import assert from "node:assert/strict";
import {
  BUILT_IN_POLICY_LINKS,
  footerPolicyLinks,
  formatPolicyDate,
  isSafePolicyPath,
  policyExcerpt,
  policyPath,
  slugifyPolicyHandle,
} from "./policyPages.js";

describe("policy pages", () => {
  it("lists footer links from the API, skipping hidden and unsafe ones", () => {
    const links = footerPolicyLinks([
      { title: "Privacy Policy", path: "/privacy-policy", showInFooter: true },
      { title: "Hidden", path: "/policies/hidden", showInFooter: false },
      { title: "Evil", path: "//evil.example", showInFooter: true },
      { title: "Script", path: "javascript:alert(1)", showInFooter: true },
      { title: "Cancellation", path: "/policies/cancellation", showInFooter: true },
    ]);
    assert.deepEqual(links, [
      { title: "Privacy Policy", path: "/privacy-policy" },
      { title: "Cancellation", path: "/policies/cancellation" },
    ]);
  });

  it("falls back to the built-in pages when the API list is missing", () => {
    assert.equal(footerPolicyLinks(null).length, BUILT_IN_POLICY_LINKS.length);
    // An empty list from the API is respected (every page hidden).
    assert.deepEqual(footerPolicyLinks([]), []);
  });

  it("knows where each page lives", () => {
    assert.equal(policyPath("return-refund"), "/return-refund");
    assert.equal(policyPath("cancellation-policy"), "/policies/cancellation-policy");
    assert.equal(isSafePolicyPath("/a"), true);
    assert.equal(isSafePolicyPath("https://x.com"), false);
  });

  it("slugifies a title the way the API does", () => {
    assert.equal(slugifyPolicyHandle("  Cancellation & Exchange Policy! "), "cancellation-exchange-policy");
    assert.equal(slugifyPolicyHandle("---"), "");
  });

  it("formats dates in India time and ignores junk", () => {
    assert.equal(formatPolicyDate("2026-12-11T20:00:00"), "December 12, 2026");
    assert.equal(formatPolicyDate(null), null);
    assert.equal(formatPolicyDate("not a date"), null);
  });

  it("builds a plain-text excerpt", () => {
    assert.equal(policyExcerpt("<h2>1. Intro</h2><p>We &amp; you.</p>"), "1. Intro We & you.");
    const long = policyExcerpt(`<p>${"word ".repeat(80)}</p>`, 30);
    assert.ok(long.length <= 30 && long.endsWith("…"));
  });
});
