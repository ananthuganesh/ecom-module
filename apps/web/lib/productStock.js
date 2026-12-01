/**
 * Whether a storefront product can still be bought.
 *
 * `totalStock` is denormalized on the product and can lag the ledger, so the
 * variants are the more reliable signal when a product has them. Matching the
 * logic ProductCard uses keeps a card from rendering "sold out" in one place
 * and being listed as available in another.
 */

function liveVariants(product) {
  const variants = Array.isArray(product?.variants) ? product.variants : [];
  return variants.filter((v) => v && !v.isDeleted);
}

/** Units available across a product's variants, or null when it has none. */
export function variantStock(product) {
  const variants = liveVariants(product);
  if (!variants.length) return null;
  return variants.reduce(
    (sum, v) => sum + Number(v.quantity ?? v.stock ?? 0),
    0
  );
}

export function productStock(product) {
  const fromVariants = variantStock(product);
  if (fromVariants !== null) return fromVariants;
  return Number(product?.totalStock ?? 0);
}

export function isProductSoldOut(product) {
  if (!product) return true;
  return productStock(product) <= 0;
}

export function isProductInStock(product) {
  return !isProductSoldOut(product);
}

/** Drop sold-out products from a list, preserving order. */
export function filterInStock(products) {
  if (!Array.isArray(products)) return [];
  return products.filter(isProductInStock);
}

/**
 * Held stock: units sitting in someone's unpaid checkout. The hold lapses
 * after a few minutes if they don't pay, so a size that's only held reads as
 * "someone's checking out the last one", not a flat "sold out".
 */
function heldCount(row) {
  const n = Number(row?.held ?? row?.heldStock ?? 0);
  return Number.isFinite(n) && n > 0 ? n : 0;
}

/** Names of sizes with nothing left to sell but some held in a checkout. */
export function heldOnlySizes(sizes) {
  if (!Array.isArray(sizes)) return [];
  return sizes
    .filter((s) => s && Number(s.stock ?? s.quantity ?? 0) <= 0 && heldCount(s) > 0)
    .map((s) => s.size);
}

/** A product without size options that's out only because it's held. */
export function isOnlyHeld(product) {
  return isProductSoldOut(product) && heldCount(product) > 0;
}

function joinSizes(names) {
  if (names.length <= 1) return names[0] || "";
  return `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}

/** Shopper-facing note for held sizes, or "" when nothing is held. */
export function heldStockMessage(sizeNames, { sized = true } = {}) {
  const names = (sizeNames || []).filter(Boolean);
  if (!sized) {
    return "Someone is checking out the last one. If they don’t buy it, it’ll be back in a few minutes.";
  }
  if (!names.length) return "";
  if (names.length === 1) {
    return `Someone is checking out the last ${names[0]}. If they don’t buy it, it’ll be back in a few minutes.`;
  }
  return `Someone is checking out the last ${joinSizes(names)}. If they don’t buy them, they’ll be back in a few minutes.`;
}
