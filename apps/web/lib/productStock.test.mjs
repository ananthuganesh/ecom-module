import { describe, it } from "node:test";
import assert from "node:assert/strict";
import {
  filterInStock,
  heldOnlySizes,
  heldStockMessage,
  isOnlyHeld,
  isProductInStock,
  isProductSoldOut,
  productStock,
  variantStock,
} from "./productStock.js";

describe("productStock", () => {
  it("sums live variants", () => {
    assert.equal(
      productStock({ variants: [{ quantity: 2 }, { quantity: 3 }] }),
      5
    );
  });

  it("accepts either quantity or stock on a variant", () => {
    assert.equal(productStock({ variants: [{ stock: 4 }] }), 4);
    assert.equal(productStock({ variants: [{ quantity: 0, stock: 7 }] }), 0);
  });

  it("ignores deleted variants", () => {
    assert.equal(
      productStock({ variants: [{ quantity: 5, isDeleted: true }, { quantity: 1 }] }),
      1
    );
  });

  it("prefers variants over a stale totalStock", () => {
    // totalStock is denormalized and can lag the ledger.
    assert.equal(productStock({ totalStock: 99, variants: [{ quantity: 0 }] }), 0);
    assert.equal(productStock({ totalStock: 0, variants: [{ quantity: 3 }] }), 3);
  });

  it("falls back to totalStock when there are no variants", () => {
    assert.equal(productStock({ totalStock: 6 }), 6);
    assert.equal(productStock({ totalStock: 6, variants: [] }), 6);
    assert.equal(productStock({}), 0);
  });
});

describe("isProductSoldOut", () => {
  it("treats zero and missing stock as sold out", () => {
    assert.equal(isProductSoldOut({ variants: [{ quantity: 0 }] }), true);
    assert.equal(isProductSoldOut({ totalStock: 0 }), true);
    assert.equal(isProductSoldOut({}), true);
    assert.equal(isProductSoldOut(null), true);
    assert.equal(isProductSoldOut(undefined), true);
  });

  it("treats any remaining unit as available", () => {
    assert.equal(isProductSoldOut({ totalStock: 1 }), false);
    assert.equal(isProductInStock({ variants: [{ quantity: 0 }, { stock: 2 }] }), true);
  });

  it("does not go negative on odd data", () => {
    assert.equal(isProductSoldOut({ totalStock: -3 }), true);
  });
});

describe("filterInStock", () => {
  it("drops sold-out products and keeps order", () => {
    const list = [
      { _id: "a", totalStock: 2 },
      { _id: "b", totalStock: 0 },
      { _id: "c", variants: [{ quantity: 1 }] },
      { _id: "d", variants: [{ quantity: 0, isDeleted: false }] },
    ];
    assert.deepEqual(
      filterInStock(list).map((p) => p._id),
      ["a", "c"]
    );
  });

  it("survives a missing or malformed list", () => {
    assert.deepEqual(filterInStock(null), []);
    assert.deepEqual(filterInStock(undefined), []);
    assert.deepEqual(filterInStock([]), []);
  });
});

describe("held stock", () => {
  const sizes = [
    { size: "S", stock: 2, held: 1 },
    { size: "M", stock: 0, held: 1 },
    { size: "L", stock: 0, held: 0 },
    { size: "XL", quantity: 0, held: 2 },
  ];

  it("lists only sizes with nothing to sell and something held", () => {
    assert.deepEqual(heldOnlySizes(sizes), ["M", "XL"]);
    assert.deepEqual(heldOnlySizes([{ size: "M", stock: 0 }]), []);
    assert.deepEqual(heldOnlySizes(null), []);
  });

  it("tells a held product from a sold-out one", () => {
    assert.equal(isOnlyHeld({ totalStock: 0, heldStock: 1 }), true);
    assert.equal(isOnlyHeld({ totalStock: 0, heldStock: 0 }), false);
    assert.equal(isOnlyHeld({ totalStock: 3, heldStock: 1 }), false);
    assert.equal(isOnlyHeld({ variants: [{ quantity: 0 }], heldStock: 2 }), true);
  });

  it("words the note for one size, several, or none", () => {
    assert.equal(
      heldStockMessage(["M"]),
      "Someone is checking out the last M. If they don’t buy it, it’ll be back in a few minutes."
    );
    assert.match(heldStockMessage(["S", "M", "XL"]), /last S, M and XL\. If they don’t buy them/);
    assert.equal(heldStockMessage([]), "");
    assert.match(heldStockMessage([], { sized: false }), /checking out the last one/);
  });
});
