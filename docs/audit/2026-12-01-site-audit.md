# Urban Aana — ecommerce audit (1 Dec 2026)

**Site:** https://urbanaana.com · **Platform:** custom build (Next.js and FastAPI) · **Market:** India
**Goal assumed:** more conversions and less cart abandonment.

**How it was tested:**
- **Live site:** headless Chrome at 1440px desktop and a 390px iPhone size.
- **Lighthouse:** home, `/collections/new-arrivals` and `/product/indian-elephant`, each on mobile and desktop.
- **Server checks:** raw HTML, headers, robots.txt, the sitemap, structured data, network requests and console errors.
- **Code:** where the site alone couldn't settle something.

**Not tested:**
- **Checkout after the phone step:** no real payment or order was made.
- **Account pages:** they need an OTP login.
- **Real-user Core Web Vitals:** these are in Search Console, which wasn't accessed.

Anything resting on those is marked **Unverified**.

> **Live site vs code.** The live site audited here did not yet include commit `c90942f`. That commit fixes four things this audit saw: the navbar appearing late on refresh, the offers box jumping in above Add to cart, the stuck strip photo, and `/all-products` moving to `/collections/all`.

Screenshots are in [`2026-12-01/`](2026-12-01/) and referenced as E1–E5.

---

## 1. Executive summary

**Overall: 60/100.** The technical base is better than most Indian D2C stores. Conversion basics are missing: there are no reviews, no COD, no way to capture leads, and mobile is slow.

**Top 5 strengths**
1. **Live one-page checkout.** Razorpay Magic Checkout is running on a live key, phone first, with offers shown inside it ("5 offers available").
2. **Clean technical SEO and security.** Every product variant has structured data covering MRP, free shipping, return policy and breadcrumbs. Security headers are strong (HSTS preload, CSP, X-Frame-Options), and old `www`/`http` addresses redirect permanently.
3. **Tracking done properly.** GA4 records the full ecommerce funnel with product data. Purchases are also sent from the server through GA4 and Meta's Conversions API, with duplicates removed, so sales aren't lost when a buyer closes the tab.
4. **An honest, complete product page.**
   - **Real social proof:** "10+ sold this week" is counted from real paid orders.
   - **Price and savings:** MRP, % off and "You save" are shown.
   - **Delivery:** an expected delivery date and "Packed and shipped within 24 hours".
   - **Fit and stock:** a size chart, sold-out sizes greyed out, and back-in-stock alerts.
5. **Desktop speed is excellent.** Lighthouse scores 94–98, pages appear in 1.0–1.3s, and nothing jumps around.

**Top 5 critical problems**
1. **Zero reviews on every product.** That includes the one selling 10+ a week. There's no social proof, and no star ratings in Google.
2. **Prepaid only, no COD.** It's hard-coded off. A large share of Indian fashion buyers want COD, so the store turns away a big part of demand.
3. **Mobile is slow.** The home page's main image takes 11.5s to appear in Lighthouse's mobile test, and the product page's takes 5.1s. Home loads about 990KB of JavaScript.
4. **Nothing captures leads, and recovery is weak.**
   - **No sign-up:** there is no email or WhatsApp sign-up anywhere.
   - **WhatsApp cart recovery isn't live:** it's built, but sits on an unmerged branch.
   - **Consent problem:** the "Send me offers" box in checkout is ticked by default.
5. **Trust and legal risks.**
   - **Typo in the main banner:** the homepage banner button says "SHOW NOW".
   - **Unbacked claim:** "Trusted by 5,000+ customers" is typed into the page, not counted from data.
   - **Licensing:** a **Luffy / One Piece** tee is on sale, and that character is owned by someone else.
   - **Short returns:** 3 days, with the customer paying return shipping.

## 2. Scorecard

| Area | Score /10 | Status |
|---|---|---|
| UX and conversion | 6 | Needs work |
| Performance | 6 (desktop 9, mobile 4) | Needs work |
| Technical SEO | 7 | Needs work |
| Content and merchandising | 5 | Needs work |
| Payments and checkout | 6 | Needs work |
| Tracking and analytics | 7 | Needs work |
| Security and compliance | 6 | Needs work |
| Accessibility | 7 | Needs work |
| Marketing readiness | 4 | Missing |
| Operations and trust | 6 | Needs work |

**Lighthouse (1 Dec 2026)**

| Page | Device | Score | Main image (LCP) | Blocking (TBT) | Layout shift (CLS) |
|---|---|---|---|---|---|
| Home | Mobile | 60 | 11.5 s | 260 ms | 0 |
| Home | Desktop | 94 | 1.3 s | 0 ms | 0 |
| Collection | Mobile | 91 | 3.1 s | 130 ms | 0 |
| Collection | Desktop | 98 | 1.0 s | 0 ms | 0 |
| Product | Mobile | 76 | 5.1 s | 180 ms | 0 |
| Product | Desktop | 96 | 1.0 s | 10 ms | 0.02 |

Accessibility scored 91–92 and SEO 92 on every page.

## 3. Detailed findings

### Strong (keep it)
- **S1. Checkout is live and frictionless.**
  - **Evidence:** the `/checkout` network calls load `magic-checkout.js` and report `mode:"live"` with an `rzp_live_` key. The checkout has Contact → Address → Payment steps and shows "5 offers available" (E4).
  - The "Test Mode" text in the page source is a hidden Razorpay ribbon (`opacity:0`), not a real test mode.
- **S2. Security headers and redirects.**
  - **Evidence:** the home page response has HSTS `max-age=31536000; includeSubDomains; preload`, a full CSP, `X-Frame-Options: DENY`, `nosniff` and a strict Permissions-Policy.
  - `www.urbanaana.com` and `http://` both 301 to the main domain.
- **S3. Product structured data.**
  - **Evidence:** `/product/indian-elephant` has a `ProductGroup` with 6 size variants. Each variant's offer includes the MRP price, free shipping in India, a `MerchantReturnPolicy` and a `BreadcrumbList`. The sitemap includes image tags.
- **S4. Analytics funnel.**
  - **Evidence (browser):** GA4 `G-Y63M1STERJ` through GTM `GTM-WVQMZLZF` fires `view_item_list`, `view_item` (INR, full item data), `add_to_cart`, `view_cart` (when the cart drawer opens) and `begin_checkout`.
  - **Evidence (server):** `apps/api/app/services/conversions.py` sends server-side purchases to GA4 and Meta's Conversions API, using event IDs so neither counts a sale twice.
- **S5. Product page essentials.**
  - **Evidence:** the page shows "🔥 10+ sold this week". It's counted from paid orders in the last 7 days, rounded down and hidden below 10, so it's honest under the CCPA dark-pattern guidelines (`apps/api/app/services/product_sales.py`).
  - It also shows "Inclusive of all taxes", "Expected Delivery: Fri, Dec 4th – Mon, Dec 7th", a size chart in inches and cm, greyed-out sold-out sizes, and back-in-stock alerts.
- **S6. Desktop performance.**
  - **Evidence:** Lighthouse desktop scores are home 94, collection 98, product 96. LCP is 1.0–1.3s and nothing shifts.
- **S7. Support and monitoring.**
  - **Evidence:** WhatsApp and phone links in the footer, a floating WhatsApp button, and Sentry error tracking. Unknown pages return a real 404 with `noindex`.
- **S8. GST invoice.**
  - **Evidence:** the invoice endpoint creates a GST tax invoice with CGST/SGST/IGST lines once a GSTIN is set (`erp_ops.ensure_order_invoice`).
  - Whether the GSTIN is filled in under Settings → General is **Unverified**.

### Missing (should exist, doesn't)
- **M1. Reviews.**
  - **Evidence:** the reviews API returns `count: 0` for all 5 products checked.
  - **Why it's failing:** the delivered email has one "Write a Review" link, and it goes to a page that needs a login.
  - **Impact:** High. **Effort:** Low–Med.
  - **Fix:**
    - **Ask twice:** request a review by email and WhatsApp 4–5 days after delivery.
    - **One tap, no login:** use a signed link to a 1-tap star screen, with photo upload.
    - **Incentive:** offer ₹100 off the next order.
    - **Backfill:** send the ask to the last 90 days of delivered orders.
    - **Display:** show stars on product cards.
- **M2. Cash on delivery.**
  - **Evidence:** `magic_checkout.py` says "Prepaid only: every shipping method answers `cod: false`". The FAQ says the same.
  - **Impact:** High. **Effort:** Low (it's a setting plus rules).
  - **Fix:** turn on COD in Magic Checkout:
    - **Fee:** ₹49–79 for COD orders.
    - **Order limit:** COD only for orders up to ₹2,500.
    - **Risk check:** use Razorpay's RTO risk score to hide COD for high-risk orders.
    - **Prepaid nudge:** "Pay online, save ₹50".
    - **Monitor:** track returned-to-origin (RTO) parcels weekly.
- **M3. Lead capture.**
  - **Evidence:** the only sign-up anywhere is the back-in-stock alert (`BackInStockNotify.jsx`). There's no pop-up.
  - **Impact:** High. **Effort:** Low.
  - **Fix:** after 15 seconds or on exit, show a sheet offering "₹100 off your first order". Ask for a WhatsApp number with an **unticked** consent box, and feed it into the WhatsApp campaigns already built.
- **M4. Category links on desktop.**
  - **Evidence:** the desktop header has only Menu, Search, Account, Wishlist and Cart (E2). Categories sit behind "Menu".
  - **Impact:** Med. **Effort:** Low.
  - **Fix:** at 1024px and wider, show inline links: New Arrivals | Best Sellers | Oversized Tees | Sale.
- **M5. Pincode check on the product page.**
  - **Evidence:** the delivery estimate is the same for everyone, with no pincode field. A check already exists in the code (`couriers.deliverability`) but isn't used here.
  - **Impact:** Med. **Effort:** Low.
  - **Fix:** add a pincode box that shows "Delivers by Thu, 4 Dec to 695001".
- **M6. Product facts buyers decide on.**
  - **Evidence:** the product details say only "Fabric Cotton", with no GSM, model height or model size. On mobile, the garment-measurement columns of the size chart are cut off (E3).
  - **Impact:** Med. **Effort:** Low.
  - **Fix:**
    - **Fabric:** add GSM and composition (e.g. "240 GSM 100% cotton").
    - **Model:** add "Model 6'0", wears L".
    - **Size chart:** make it fit on a phone screen.
- **M7. Order tracking for guests.**
  - **Evidence:** there's no "Track order" link in the footer, and no public tracking page. The only tracking API route is `POST /meta`.
  - **Impact:** Med; it causes "where is my order" support tickets. **Effort:** Med.
  - **Fix:** a `/track` page where customers enter their order number and phone. The courier status data already exists.
- **M8. Cookie and consent notice.**
  - **Evidence:** no banner. Lighthouse flags the Meta third-party cookie (`facebook.com/tr`).
  - **Impact:** Med (DPDP Act readiness). **Effort:** Low.
  - **Fix:** a simple notice with accept/reject, wired to GA4 Consent Mode v2 and the Meta Pixel's consent setting.
- **M9. Google Ads conversion tag.**
  - **Evidence:** the GTM container has GA4 tags only, with no `AW-` tag.
  - **Impact:** High *if* Google Ads is run (**Unverified**). **Effort:** Low.
  - **Fix:** import the GA4 purchase as a Google Ads conversion and turn on enhanced conversions.

### Missed opportunities (exists, underused)
- **O1. WhatsApp cart recovery isn't live.**
  - **Evidence:** live recovery is email only. The WhatsApp flow is built on the `whatsapp-integration` branch, which isn't merged.
  - **Impact:** High. **Effort:** Low once the WhatsApp setup with Meta is done.
  - **Fix:** merge the branch and finish the Meta setup.
- **O2. Cart drawer doesn't push order value up.**
  - **Evidence:** the drawer shows only the item, total and "You save". The "BUY2GET250" offer is never mentioned there.
  - **Impact:** Med. **Effort:** Low.
  - **Fix:** add a progress bar ("Add 1 more tee, get ₹250 off") and 2 recommended tees.
- **O3. Returns policy.**
  - **Evidence:** returns are allowed within 3 days, and the customer pays return shipping (the return-policy structured data and `/return-refund`).
  - **Impact:** Med. **Effort:** Low (a policy decision).
  - **Fix:** offer a 7-day free size exchange. Paid returns can stay.
- **O4. Collection pages are thin.**
  - **Evidence:** collection pages start straight with filters and have no intro text (E5). The titles are bare: "T-Shirt | Urban Aana".
  - **Impact:** Med (SEO). **Effort:** Low.
  - **Fix:** add 80–120 words of intro and a short FAQ. Rename "T-Shirt" to "Oversized T-Shirts", with a title like "Oversized T-Shirts for Men & Women | Urban Aana".
- **O5. Home page title.**
  - **Evidence:** the home title is "URBAN AANA | Premium Streetwear".
  - **Impact:** Med. **Effort:** Low.
  - **Fix:** "Urban Aana – Oversized T-Shirts & Kerala Streetwear Online".
- **O6. Search is exact-match only.**
  - **Evidence:**
    - "oversize tee" finds 0 products, even though every product is an "Oversized T-Shirt".
    - "hoodie" shows a dead end with no suggestions.
  - **Impact:** Med. **Effort:** Low–Med.
  - **Fix:**
    - **Synonyms:** treat tee, tshirt and t-shirt as the same, and oversize and oversized as the same.
    - **Fuzzy matching:** add typo-tolerant search (MongoDB Atlas Search).
    - **Empty results:** show best sellers instead of a dead end.
- **O7. Product and collection pages are never cached.**
  - **Evidence:** they're sent `Cache-Control: private, no-store`. Cloudflare reports `DYNAMIC`, meaning it caches nothing, so every visit is rendered fresh on the 2-CPU server.
  - **Impact:** Med (speed and server load). **Effort:** Med.
  - **Fix:** let the server cache each page for 5 minutes and refresh it in the background (Next.js ISR), and add a Cloudflare HTML cache rule.
- **O8. Two GA4 funnel steps are wrong.**
  - **Evidence:**
    - `add_payment_info` fires the moment checkout loads, because Razorpay opens automatically.
    - The `/cart` page fires no `view_cart` event.
  - **Impact:** Med (you can't see where checkout leaks). **Effort:** Low.
  - **Fix:** fire `add_payment_info` from Razorpay's payment-step callback, and fire `view_cart` when `/cart` loads.
- **O9. Razorpay checkout shows a generic "U" instead of the logo.**
  - **Evidence:** E4.
  - **Impact:** Med (trust at the payment step). **Effort:** 10 minutes.
  - **Fix:** upload the logo under Razorpay Dashboard → Settings → Branding.
- **O10. The 404 page copy doesn't fit the brand.**
  - **Evidence:** the 404 page says "404 Lost in Modesty… as modest as our collection" and shows no products.
  - **Impact:** Low. **Effort:** Low.
  - **Fix:** rewrite it in the brand's voice and show best sellers and search.
- **O11. Inconsistent product naming.**
  - **Evidence:** "Escape to Become Oversized **TShirt**" sits next to "…T-Shirt". The heading "Luffy - The Onepiece" doesn't match the page title "Luffy The One Piece".
  - **Impact:** Low. **Effort:** Low.
  - **Fix:** one naming pattern, e.g. "Design Name Oversized T-Shirt".

### Broken or risky
- **B1. Typo in the main banner: "SHOW NOW".**
  - **Evidence:** both the mobile and desktop banners (E1, E2). The text is inside the image itself, not on the page.
  - "*T&C Apply" on the banner links nowhere.
  - **Impact:** Med (it's the first thing every visitor sees). **Effort:** Low.
  - **Fix:** re-export the banner with "SHOP NOW" and link the T&C.
- **B2. Mobile pages load slowly.**
  - **Evidence:** Lighthouse mobile scores the home page 60, with its main image appearing at 11.5s, and the product page 76, at 5.1s. The causes:
    - **Video posters:** the two video posters further down the page load at full size (52KB + 48KB) within 0.8s, ahead of the hero image.
    - **Slideshow:** it switches every 6s (`AUTO_MS = 6000`), and each new slide can count as a new "largest paint".
    - **JavaScript:** about 990KB in total — GTM 127KB, Google's gtag 183KB, Meta about 280KB, and the app's largest chunk 136KB, of which 76KB is unused.
  - **Impact:** High. **Effort:** Med.
  - **Fix:**
    - **Posters:** only load them as they come near the screen.
    - **Slideshow:** stop it auto-advancing until the visitor interacts, and don't preload slide 2.
    - **Meta Pixel:** load it once the page is idle.
- **B3. The home banner image downloads on every page.**
  - **Evidence:** Chrome logs "preloaded but not used" for the hero banner on product, collection and cart pages, yet those pages' HTML has no such preload. The likely cause is that the logo link prefetches the home page, including its image preloads.
  - **Impact:** Med (it competes with the product photo on mobile). **Effort:** Low.
  - **Fix:** turn off prefetching on the navbar and footer links to `/`.
- **B4. Marketing consent is ticked by default.**
  - **Evidence:** in checkout, "Send me offers and order updates" is pre-ticked (E4).
  - **Impact:** High (DPDP Act consent rules, and WhatsApp quality if people complain). **Effort:** Low.
  - **Fix:** make it unticked by default in the Magic Checkout settings, and only market to people who tick it.
- **B5. Licensing risk on the Luffy / One Piece tee.**
  - **Evidence:** `/product/luffy-the-onepiece` is live. Whether a licence is held is **Unverified**.
  - **Impact:** High (legal notice, ad rejection, catalogue takedowns). **Effort:** Low.
  - **Fix:** confirm the licence, or remove or rename the design, and keep it out of ads.
- **B6. "Trusted by 5,000+ customers" isn't backed by data.**
  - **Evidence:** it's typed directly into `apps/web/app/product/[id]/ProductDetailClient.jsx:1204`. Whether it's accurate is **Unverified**.
  - **Impact:** Med (consumer-protection exposure). **Effort:** Low.
  - **Fix:** count it from distinct paying customers, as "sold this week" already does, or remove it.
- **B7. Meta Pixel currency warning on every page.**
  - **Evidence:** Chrome logs "[Meta Pixel] Invalid parameter format for currency" on every page. The store's own Pixel code always sends `"INR"` (`lib/metaPixel.js`), so the likely source is Meta's automatic event detection.
  - **Impact:** Med (weaker ad optimisation). **Effort:** Low.
  - **Fix:** check Meta Events Manager → Diagnostics, and turn off "Automatically detected events" if they're the cause.
- **B8. Shipping message is inconsistent.**
  - **Evidence:** the cart says "Shipping FREE", the structured data says ₹0, and checkout says "Calculated at next step". Shipping fees come from admin-set zones, which are **Unverified**.
  - **Impact:** Med. **Effort:** Low.
  - **Fix:** if shipping is truly free everywhere, say "Free shipping across India" everywhere. If not, correct the cart and the structured data.
- **B9. Contrast and tap targets.**
  - **Evidence:** Lighthouse flags 17–24 contrast failures per page:
    - **Card text:** grey `#8a8f93` at 10px.
    - **MRP:** `#afb2b4` at 9px.
    - **Wishlist hearts:** below 24px, too small to tap reliably.
  - **Impact:** Med. **Effort:** Low.
  - **Fix:** text at least 12px in `#6b7280` or darker, and a 44px tap area for the heart.
- **B10. Legal details aren't on the contact page.**
  - **Evidence:** `/contact` has no address, grievance officer or GSTIN. They appear only inside the policy pages.
  - **Impact:** Med (E-Commerce Rules 2020). **Effort:** Low.
  - **Fix:** add a legal block to the contact page and the footer.
- **B11. Minor technical issues.**
  - **Evidence:**
    - **Version header:** the site sends `x-powered-by: Next.js`, revealing what it runs on.
    - **Temporary redirect:** `/shipping` redirects with a temporary 307 instead of a permanent one.
    - **Sitemap dates:** every page has the same `lastmod`, stamped when the sitemap is requested.
  - **Impact:** Low. **Effort:** Low.
  - **Fix:**
    - **Header:** turn it off with `poweredByHeader: false`.
    - **Redirect:** make `/shipping` a permanent 301.
    - **Sitemap:** use each product's real update date.

## 4. Prioritised action plan

**Quick wins (under 1 week)**
1. Deploy `c90942f`.
2. Fix the banner typo and link the T&C (B1).
3. Upload the logo to Razorpay and untick the consent box (O9, B4).
4. Launch review requests, including the backfill to past buyers (M1).
5. Remove or compute the "5,000+" claim, and resolve the Luffy design (B6, B5).
6. Mobile speed: posters, slideshow, logo prefetch and Pixel timing (B2, B3).
7. Desktop category links (M4).
8. Tracking fixes: `view_cart`, `add_payment_info` and the Meta diagnostics (O8, B7).
9. Contrast and tap targets (B9), and the legal block on the contact page (B10).

**30-day fixes**
1. COD with fee, order limit and RTO rules (M2).
2. Merge WhatsApp: cart recovery and order updates (O1).
3. WhatsApp-first lead capture with real opt-in (M3).
4. Product page: pincode check, GSM, model size, mobile size chart (M5, M6).
5. Cart nudge for BUY2GET250 plus cross-sell (O2).
6. Collection and home copy and titles (O4, O5).
7. Search synonyms and empty-result fallback (O6).
8. 7-day free size exchange (O3).
9. Page caching (O7) and the consent notice (M8).

**90-day upgrades**
1. Guest order tracking and a self-serve exchange portal (M7).
2. Photo reviews and shoppable Instagram reels.
3. Post-purchase WhatsApp flows: a cross-sell at 21 days and a win-back at 60 days.
4. Collection pages for occasions and themes (Onam and Vishu drops, Malayalam typography).
5. Watch real-user speed in Search Console, and track RTO and returns by size.

## 5. Estimated revenue impact of the top 10 fixes

**Assumed baseline:** 25,000 sessions a month, 1.2% conversion and ₹1,350 average order. That's about 300 orders and **₹4.05 lakh a month**. Swap in the real GA4 figures. The uplifts are industry ranges, not measured on this site, and they overlap, so **don't add them up**. A realistic combined result is +30–45% within 90 days.

| Fix | Assumption | Uplift | ₹/month (mid) |
|---|---|---|---|
| COD with rules (M2) | 35–45% of new orders pick COD; 25% of those come back undelivered (RTO), counted in the net | +10–20% orders | ₹61k |
| WhatsApp cart recovery (O1) | ~700 abandoned checkouts, 60% with a phone, 8% recovered | ~34 orders | ₹46k |
| Reviews, 5+ per product (M1) | Visible stars on cards and product pages | +8–12% conversion | ₹40k |
| Lead capture (M3) | 3% of visitors opt in, 2.5% incremental conversion | ~19 orders | ₹26k |
| BUY2 nudge and cross-sell (O2) | Higher average order | +5–8% AOV | ₹24k |
| Mobile speed (B2, B3) | Mobile ≈80% of traffic | +4–8% mobile conversion | ₹20k |
| 7-day free size exchange (O3) | Net of exchange shipping | +3% conversion | ₹12k |
| Product facts and pincode check (M5, M6) | Fewer fit doubts and size returns | +2–4% conversion | ₹12k |
| Trust fixes (B1, O9, B6) | Banner typo, checkout logo, claims | +1–2% | ₹6k |
| Desktop category links (M4) | Desktop ≈20% of traffic | +1% overall | ₹4k |

## 6. Tools and apps

- **Use what's already there.**
  - **COD:** a Razorpay Magic Checkout setting, nothing to buy.
  - **WhatsApp:** the direct Meta Cloud API build. Skip paid WhatsApp providers like AiSensy or Interakt (about ₹2–3k a month).
  - **Reviews:** the existing review system just needs the request flow. Don't buy a reviews app.
- **Add (free).**
  - **Microsoft Clarity:** heatmaps and session recordings for mobile UX. The component is already in the code; it only needs a project ID.
  - **MongoDB Atlas Search:** typo-tolerant search on the current database.
- **Not worth it at this size.**
  - **Algolia:** too much for about 20 products.
  - **Server-side GTM:** purchases are already sent from the server.
  - **Partytown:** risky for the small gain.
  - **Paid consent platforms (e.g. OneTrust):** a simple banner is enough.
  - **Loyalty apps:** wait until the repeat-purchase rate is known.
  - **A blog CMS:** write collection copy first.

---

## Evidence

| Ref | What it shows | File |
|---|---|---|
| E1 | Mobile home: "SHOW NOW" banner typo, slideshow | [e1-mobile-home.jpg](2026-12-01/e1-mobile-home.jpg) |
| E2 | Desktop home: header with no category links, typo | [e2-desktop-home.jpg](2026-12-01/e2-desktop-home.jpg) |
| E3 | Mobile size chart cut off (the cart drawer behind it is incidental) | [e3-mobile-size-chart.jpg](2026-12-01/e3-mobile-size-chart.jpg) |
| E4 | Razorpay checkout: "U" logo, pre-ticked consent, 5 offers | [e4-mobile-checkout.jpg](2026-12-01/e4-mobile-checkout.jpg) |
| E5 | Collection page: no intro copy, low-contrast card text | [e5-mobile-collection.jpg](2026-12-01/e5-mobile-collection.jpg) |

The Lighthouse reports and journey logs were run on 1 Dec 2026 and aren't committed; their key numbers are in §2 and §3.
