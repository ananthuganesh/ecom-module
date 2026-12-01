"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { Heart } from "@/components/icons";
import ProductGrid from "@/components/storefront/ProductGrid";
import { productService } from "@/api";
import { useWishlistStore } from "@/store/useWishlistStore";

export default function WishlistPage() {
  const items = useWishlistStore((s) => s.items);
  // Wishlist entries are snapshots saved to localStorage when the heart was
  // tapped, so their stock is frozen at that moment and a since-sold-out size
  // still renders as available. Re-read the live products on mount.
  const [fresh, setFresh] = useState({});

  const ids = useMemo(
    () => items.map((p) => String(p._id || p.id || "")).filter(Boolean),
    [items]
  );
  const idsKey = ids.join(",");

  useEffect(() => {
    if (!ids.length) return;
    let cancelled = false;

    (async () => {
      const results = await Promise.allSettled(
        ids.map((id) => productService.getById(id))
      );
      if (cancelled) return;
      const next = {};
      results.forEach((result, i) => {
        if (result.status === "fulfilled" && result.value) {
          next[ids[i]] = result.value;
        }
      });
      setFresh(next);
    })();

    return () => {
      cancelled = true;
    };
  }, [idsKey]);

  // Live data wins for stock; the snapshot still covers a product that has
  // since been deleted or failed to load.
  const shownItems = items.map((product) => {
    const id = String(product._id || product.id || "");
    const live = fresh[id];
    if (!live) return product;
    return {
      ...product,
      ...live,
      _id: id,
      variants: live.variants ?? product.variants,
      totalStock: live.totalStock ?? product.totalStock,
    };
  });

  return (
    <div className="min-h-[60vh] bg-white px-4 py-8 md:px-4 md:py-12 lg:px-8">
      <header className="mb-6 text-center md:mb-8">
        <h1 className="title-knewave text-2xl leading-none tracking-tight normal-case md:text-4xl">
          My <span className="title-knewave-accent">Wishlist</span>
        </h1>
      </header>

      {!items.length ? (
        <div className="flex flex-col items-center justify-center rounded-2xl border border-dashed border-gray-200 px-6 py-20 text-center">
          <Heart className="mb-4 h-10 w-10 text-gray-300" strokeWidth={1.5} />
          <h2 className="text-lg font-semibold text-gray-900">No saved items yet</h2>
          <p className="mt-2 max-w-sm text-sm text-gray-500">
            Tap the heart on a product to save it here for later.
          </p>
          <Link
            href="/collections/all"
            className="mt-6 inline-flex items-center justify-center rounded-lg bg-[#DF1721] px-6 py-2 text-sm text-white transition-colors hover:bg-[#B5121B]"
          >
            Browse products
          </Link>
        </div>
      ) : (
        <ProductGrid
          products={shownItems}
          listName="Wishlist"
          listId="wishlist"
          priorityCount={0}
        />
      )}
    </div>
  );
}
