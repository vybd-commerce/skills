---
name: shopify-onboarding
description: Use when onboarding a brand's products onto a Shopify store - list each product, stock it per warehouse, set weights, make sure its warehouses can ship, publish it, and confirm it is ready to ship. Works the same for every brand; only the brand's data file changes.
---

# Shopify onboarding

Goal: every product in the brand's data file is listed, stocked in the right warehouses, has a weight, ships from those warehouses and is live on the Online Store, so it is ready to ship as soon as a customer orders.

The steps are the same for every brand. Only the data file changes: one JSON file per brand in `brands/`. `brands/sample-brand.json` is the template.

## Rules

- Test store first. Real brand stores only after a clean run on a test store.
- Never guess weights, stock, prices or addresses. Missing data goes back to the brand.
- Always run `plan` and show it to a person. Run `apply` only after they say yes.
- Never print, save or paste access tokens.
- Safe to re-run: products are matched by handle, variants by SKU, warehouses by name. A second run updates; it never duplicates.

## Steps

1. **Collect.** Fill a copy of `brands/sample-brand.json` for the brand:
   - `store`: the `<name>.myshopify.com` domain
   - `warehouses`: name and address (address1, city, zip, countryCode, provinceCode where the country has them)
   - `products`: handle, title, description, vendor, product type, image URLs, options (e.g. `["Size"]`), and per variant: SKU, price, weight (in `weight_unit`), option values and stock per warehouse name
2. **Check.** `python scripts/onboard.py check brands/<brand>.json`. It lists every gap. Send the list to the brand and wait.
3. **Sign in** (once per store, opens a browser for approval):
   ```
   shopify store auth --store <store> --scopes read_products,write_products,read_inventory,write_inventory,read_locations,write_locations,read_publications,write_publications,read_shipping,write_shipping
   ```
4. **Plan.** `python scripts/onboard.py plan brands/<brand>.json`. Read-only. Shows warehouses to create, warehouses to add to shipping, products to create or update with price, weight and stock, and warnings. Show it and wait for a yes.
5. **Apply.** `python scripts/onboard.py apply brands/<brand>.json --yes`. In order:
   1. Creates missing warehouses (`locationAdd`).
   2. Adds stocked warehouses that can't ship yet to the store's general shipping profile (`deliveryProfileUpdate`).
   3. Creates or updates each product with its variants, weights, images and stock per warehouse in one call (`productSet`).
   4. Publishes each product to the Online Store (`publishablePublish`).
   5. Runs `verify`.
6. **Verify.** `python scripts/onboard.py verify brands/<brand>.json`. One line per product, PASS or the checks that failed: listed, active, published, and per SKU price, weight, ships, stock per warehouse, and warehouse can ship. Exit code 0 means everything passed.
7. **Report.** Paste the verify table, plus any warnings from the plan.

## If something fails

- `check` fails: data gaps. Ask the brand; don't fill them in.
- `plan` warns the general shipping profile has no zones: the store has no shipping set up at all. A person sets up at least one zone and rate first.
- `apply` stops on a Shopify error: it prints which step and why. Fix the data or the store, then re-run; finished steps are skipped or updated, not duplicated.
- `shopify store execute failed` about auth: run step 3 again (the sign-in can expire).

## Not covered yet

- Shipping rates and zones (uses whatever the store's general profile has).
- Shipping labels and carrier or 3PL connections.
- Separate shipping profiles per product.
- Bulk loads of hundreds of products (one call per product today; move to `store bulk execute` when needed).
- Running for many stores without a person signing in to each (needs a long-lived app token instead of `store auth`).
