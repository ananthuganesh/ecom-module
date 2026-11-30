import { describe, it } from "node:test";
import assert from "node:assert/strict";
import {
  approvedTemplates,
  audienceLabel,
  campaignFunnel,
  messageStatusMeta,
  missingParams,
  paramsForTemplate,
  parseTemplateKey,
  renderPreview,
  templateKey,
  templateShape,
  testParams,
  tierLimit,
} from "./whatsappTemplate.js";

const ABANDONED = {
  name: "abandoned_cart",
  language: "en",
  status: "APPROVED",
  category: "MARKETING",
  components: [
    { type: "HEADER", format: "IMAGE" },
    { type: "BODY", text: "Hi {{1}}, your {{2}} worth ₹{{3}} are waiting. {{1}}, don't miss out!" },
    { type: "FOOTER", text: "Reply STOP to opt out" },
    {
      type: "BUTTONS",
      buttons: [
        { type: "QUICK_REPLY", text: "Stop promotions" },
        { type: "URL", text: "Checkout", url: "https://urbanaana.com/cart/recover?token={{1}}" },
      ],
    },
  ],
};

describe("templateShape", () => {
  it("reads header, unique body variables, footer and the dynamic URL button", () => {
    const shape = templateShape(ABANDONED);
    assert.equal(shape.headerFormat, "IMAGE");
    assert.deepEqual(shape.bodyVars, ["1", "2", "3"]);
    assert.equal(shape.footerText, "Reply STOP to opt out");
    assert.deepEqual(shape.urlButton, { index: 1, url: "https://urbanaana.com/cart/recover?token={{1}}", text: "Checkout" });
  });

  it("handles named parameters and static URL buttons", () => {
    const shape = templateShape({
      parameter_format: "NAMED",
      components: [
        { type: "BODY", text: "Hey {{first_name}}, use {{code}}" },
        { type: "BUTTONS", buttons: [{ type: "URL", text: "Shop", url: "https://urbanaana.com/shop" }] },
      ],
    });
    assert.deepEqual(shape.bodyVars, ["first_name", "code"]);
    assert.equal(shape.urlButton, null);
  });
});

describe("campaign params", () => {
  it("sizes params to the template and defaults the first to first name", () => {
    const shape = templateShape(ABANDONED);
    const params = paramsForTemplate(shape, [{ source: "name" }]);
    assert.deepEqual(params, [
      { source: "name", value: "" },
      { source: "static", value: "" },
      { source: "static", value: "" },
    ]);
    assert.deepEqual(missingParams(params), [1, 2]);
  });

  it("renders a preview with sample values and leaves blanks visible", () => {
    const shape = templateShape(ABANDONED);
    const text = renderPreview(shape, [{ source: "firstName" }, { source: "static", value: "2 pieces" }, { source: "static", value: "" }], {
      sampleName: "Ravi Kumar",
    });
    assert.equal(text, "Hi Ravi, your 2 pieces worth ₹{{3}} are waiting. Ravi, don't miss out!");
  });
});

describe("template lists and labels", () => {
  it("keeps approved templates, marketing first", () => {
    const list = approvedTemplates([
      { name: "order_shipped", status: "APPROVED", category: "UTILITY" },
      { name: "draft_one", status: "PENDING", category: "MARKETING" },
      { name: "drop_launch", status: "APPROVED", category: "MARKETING" },
    ]);
    assert.deepEqual(list.map((t) => t.name), ["drop_launch", "order_shipped"]);
  });

  it("round-trips template keys", () => {
    assert.deepEqual(parseTemplateKey(templateKey({ name: "drop", language: "en_US" })), { name: "drop", language: "en_US" });
  });

  it("labels statuses and audiences", () => {
    assert.equal(messageStatusMeta("read").label, "Read");
    assert.equal(messageStatusMeta(null).label, "Not sent");
    assert.equal(audienceLabel({ segment: "inactive_days", days: 60 }), "No order in the last 60 days");
    assert.equal(audienceLabel({}), "All subscribed customers");
  });

  it("computes funnel rates against accepted messages", () => {
    const f = campaignFunnel({ total: 200, sent: 180, delivered: 150, read: 90, failed: 25 });
    assert.equal(f.deliveredRate, 83.3);
    assert.equal(f.readRate, 50);
    assert.equal(campaignFunnel({}).deliveredRate, 0);
  });
});


describe("sending helpers", () => {
  it("reads messaging tiers", () => {
    assert.equal(tierLimit("TIER_250"), 250);
    assert.equal(tierLimit("TIER_10K"), 10000);
    assert.equal(tierLimit("TIER_UNLIMITED"), null);
    assert.equal(tierLimit(undefined), null);
  });

  it("fills test-send params", () => {
    assert.deepEqual(
      testParams([{ source: "firstName" }, { source: "name" }, { source: "static", value: "DROP07" }, { source: "static" }]),
      ["Asha", "Asha Rao", "DROP07", "-"]
    );
  });
});
