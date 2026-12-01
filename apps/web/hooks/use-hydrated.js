import { useSyncExternalStore } from "react";

const subscribe = () => () => {};

/**
 * False on the server and during hydration, true right after (and on every later
 * mount). Gate UI that reads localStorage-backed stores (cart, wishlist, saved
 * login) on it, so the first client render matches the server HTML instead of
 * causing a hydration mismatch.
 */
export function useHydrated() {
  return useSyncExternalStore(
    subscribe,
    () => true,
    () => false
  );
}
