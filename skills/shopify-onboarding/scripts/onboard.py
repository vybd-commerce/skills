"""Shopify onboarding: list products, stock them per warehouse, set weights, publish, verify.

Usage:
  python onboard.py check  <brand.json>            validate the data file, no store access
  python onboard.py plan   <brand.json>            read the store, print what apply would change
  python onboard.py apply  <brand.json> --yes      make the changes (after a human approved the plan)
  python onboard.py verify <brand.json>            read every product back and report pass/fail

Every store call goes through `shopify store execute`, so the CLI must be signed in first:
  shopify store auth --store <store> --scopes read_products,write_products,read_inventory,write_inventory,read_locations,write_locations,read_publications,write_publications,read_shipping
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

WEIGHT_UNITS = {"GRAMS", "KILOGRAMS", "OUNCES", "POUNDS"}
ONLINE_STORE = "Online Store"


# ---------- data file ----------

def check(brand):
    """Return a list of human-readable gaps. Empty list = good to go."""
    gaps = []
    need = lambda obj, key, where: gaps.append(f"{where}: missing '{key}'") if obj.get(key) in (None, "", []) else None
    for key in ("brand", "store", "warehouses", "products"):
        need(brand, key, "brand file")
    if brand.get("weight_unit", "GRAMS") not in WEIGHT_UNITS:
        gaps.append(f"brand file: weight_unit must be one of {sorted(WEIGHT_UNITS)}")
    if brand.get("store") and not str(brand["store"]).endswith(".myshopify.com"):
        gaps.append("brand file: store must be the <name>.myshopify.com domain")

    names = set()
    for i, w in enumerate(brand.get("warehouses") or []):
        where = f"warehouse {i + 1}"
        need(w, "name", where)
        addr = w.get("address") or {}
        for key in ("address1", "city", "zip", "countryCode"):
            need(addr, key, f"{where} ({w.get('name', '?')}) address")
        if w.get("name") in names:
            gaps.append(f"{where}: duplicate name '{w['name']}'")
        names.add(w.get("name"))

    handles, skus = set(), set()
    for i, p in enumerate(brand.get("products") or []):
        where = f"product {i + 1} ({p.get('handle') or p.get('title') or '?'})"
        for key in ("handle", "title", "variants"):
            need(p, key, where)
        if p.get("handle") in handles:
            gaps.append(f"{where}: duplicate handle")
        handles.add(p.get("handle"))
        options = p.get("options") or []
        if len(p.get("variants") or []) > 1 and not options:
            gaps.append(f"{where}: several variants need 'options' (e.g. [\"Size\"])")
        seen_combos = set()
        for j, v in enumerate(p.get("variants") or []):
            vw = f"{where} variant {j + 1} ({v.get('sku', '?')})"
            for key in ("sku", "price", "weight", "stock"):
                need(v, key, vw)
            if v.get("sku") in skus:
                gaps.append(f"{vw}: duplicate SKU")
            skus.add(v.get("sku"))
            try:
                if float(v.get("price", "x")) < 0:
                    raise ValueError
            except ValueError:
                gaps.append(f"{vw}: price must be a number")
            w = v.get("weight")
            if not isinstance(w, (int, float)) or w <= 0:
                gaps.append(f"{vw}: weight must be a positive number (never guess it)")
            for opt in options:
                if not (v.get("options") or {}).get(opt):
                    gaps.append(f"{vw}: missing value for option '{opt}'")
            combo = tuple((v.get("options") or {}).get(o) for o in options)
            if options and combo in seen_combos:
                gaps.append(f"{vw}: same options as another variant")
            seen_combos.add(combo)
            for loc, qty in (v.get("stock") or {}).items():
                if loc not in names:
                    gaps.append(f"{vw}: stock at unknown warehouse '{loc}'")
                if not isinstance(qty, int) or qty < 0:
                    gaps.append(f"{vw}: stock at '{loc}' must be a whole number >= 0")
    return gaps


# ---------- store access ----------

def gql(store, query, variables=None, mutate=False):
    shopify = shutil.which("shopify") or "shopify"
    with tempfile.TemporaryDirectory() as tmp:
        qf, vf = Path(tmp, "q.graphql"), Path(tmp, "v.json")
        qf.write_text(query, encoding="utf-8")
        vf.write_text(json.dumps(variables or {}), encoding="utf-8")
        out = Path(tmp, "out.json")
        cmd = [shopify, "store", "execute", "--store", store, "--query-file", str(qf),
               "--variable-file", str(vf), "--output-file", str(out), "--no-input", "--no-color"]
        if mutate:
            cmd.append("--allow-mutations")
        run = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
        if run.returncode != 0 or not out.exists():
            raise SystemExit(f"shopify store execute failed:\n{run.stdout}\n{run.stderr}")
        data = json.loads(out.read_text(encoding="utf-8"))
    data = data.get("data", data)
    return data


def user_errors(payload, what):
    errs = payload.get("userErrors") or []
    if errs:
        raise SystemExit(f"{what} failed: " + "; ".join(f"{e.get('field')}: {e.get('message')}" for e in errs))


Q_LOCATIONS = "{ locations(first: 50) { nodes { id name isActive fulfillsOnlineOrders } } }"
Q_PUBLICATIONS = "{ publications(first: 20) { nodes { id name } } }"
Q_PRODUCT = """query($q: String!) { products(first: 1, query: $q) { nodes {
  id handle title status
  variants(first: 100) { nodes { id sku } } } } }"""
Q_SHIPPING = """{ deliveryProfiles(first: 20) { nodes { id name default
  profileLocationGroups { locationGroup { id locations(first: 50) { nodes { id name } } }
    locationGroupZones(first: 50) { nodes { zone { name } } } } } } }"""


def read_store(brand):
    store = brand["store"]
    locations = {l["name"]: l for l in gql(store, Q_LOCATIONS)["locations"]["nodes"]}
    pubs = {p["name"]: p["id"] for p in gql(store, Q_PUBLICATIONS)["publications"]["nodes"]}
    products = {}
    for p in brand["products"]:
        found = gql(store, Q_PRODUCT, {"q": f"handle:{p['handle']}"})["products"]["nodes"]
        products[p["handle"]] = found[0] if found and found[0]["handle"] == p["handle"] else None
    shipped = set()  # location names that sit in a shipping profile with at least one zone
    general = None   # (profile id, location group id) of the default profile's first zoned group
    for prof in gql(store, Q_SHIPPING)["deliveryProfiles"]["nodes"]:
        for grp in prof["profileLocationGroups"]:
            if grp["locationGroupZones"]["nodes"]:
                shipped |= {l["name"] for l in grp["locationGroup"]["locations"]["nodes"]}
                if prof["default"] and not general:
                    general = (prof["id"], grp["locationGroup"]["id"])
    return locations, pubs, products, shipped, general


def make_plan(brand):
    locations, pubs, products, shipped, general = read_store(brand)
    plan = {"create_warehouses": [], "add_to_shipping": [], "products": [], "warnings": []}
    for w in brand["warehouses"]:
        if w["name"] not in locations:
            plan["create_warehouses"].append(w["name"])
        elif not locations[w["name"]]["isActive"]:
            plan["warnings"].append(f"Warehouse '{w['name']}' exists but is inactive")
    if ONLINE_STORE not in pubs:
        plan["warnings"].append("No 'Online Store' sales channel found; products will not be published")
    for p in brand["products"]:
        existing = products[p["handle"]]
        plan["products"].append({
            "handle": p["handle"], "action": "update" if existing else "create",
            "variants": [{"sku": v["sku"], "price": v["price"], "weight": f"{v['weight']} {brand.get('weight_unit', 'GRAMS').lower()}",
                          "stock": v["stock"]} for v in p["variants"]],
        })
    stocked = {loc for p in brand["products"] for v in p["variants"] for loc, q in v["stock"].items()}
    for loc in sorted(stocked - shipped):
        if general:
            plan["add_to_shipping"].append(loc)
        else:
            plan["warnings"].append(f"Warehouse '{loc}' can't ship: the store's general shipping profile has no zones. Set one up first.")
    return plan


# ---------- changes ----------

M_LOCATION = """mutation($input: LocationAddInput!) { locationAdd(input: $input) {
  location { id name } userErrors { field message } } }"""
M_PRODUCT = """mutation($input: ProductSetInput!) { productSet(input: $input, synchronous: true) {
  product { id handle } userErrors { field message code } } }"""
M_SHIPPING = """mutation($id: ID!, $profile: DeliveryProfileInput!) { deliveryProfileUpdate(id: $id, profile: $profile) {
  profile { id } userErrors { field message } } }"""
M_PUBLISH = """mutation($id: ID!, $pub: ID!) { publishablePublish(id: $id, input: [{publicationId: $pub}]) {
  userErrors { field message } } }"""


def product_input(brand, p, existing, loc_ids):
    unit = brand.get("weight_unit", "GRAMS")
    options = p.get("options") or []
    if options:
        product_options = [{"name": o, "values": [{"name": n} for n in dict.fromkeys(v["options"][o] for v in p["variants"])]}
                           for o in options]
    else:
        product_options = [{"name": "Title", "values": [{"name": "Default Title"}]}]
    variants = []
    for v in p["variants"]:
        opt_values = ([{"optionName": o, "name": v["options"][o]} for o in options]
                      or [{"optionName": "Title", "name": "Default Title"}])
        variant = {
            "optionValues": opt_values,
            "price": str(v["price"]),
            "inventoryItem": {"sku": v["sku"], "tracked": True, "requiresShipping": True,
                              "measurement": {"weight": {"value": float(v["weight"]), "unit": unit}}},
            "inventoryQuantities": [{"locationId": loc_ids[loc], "name": "available", "quantity": qty}
                                    for loc, qty in v["stock"].items()],
        }
        if v.get("compare_at_price"):
            variant["compareAtPrice"] = str(v["compare_at_price"])
        if existing:  # keep the same variant ids on re-runs
            match = next((ev["id"] for ev in existing["variants"]["nodes"] if ev["sku"] == v["sku"]), None)
            if match:
                variant["id"] = match
        variants.append(variant)
    data = {
        "handle": p["handle"], "title": p["title"], "descriptionHtml": p.get("description", ""),
        "vendor": p.get("vendor", brand["brand"]), "productType": p.get("product_type", ""),
        "status": "ACTIVE", "productOptions": product_options, "variants": variants,
    }
    if p.get("images"):
        data["files"] = [{"originalSource": u, "contentType": "IMAGE", "alt": p["title"]} for u in p["images"]]
    if existing:
        data["id"] = existing["id"]
    return data


def apply(brand):
    store = brand["store"]
    locations, pubs, products, shipped, general = read_store(brand)
    loc_ids = {n: l["id"] for n, l in locations.items()}
    for w in brand["warehouses"]:
        if w["name"] in loc_ids:
            continue
        res = gql(store, M_LOCATION, {"input": {"name": w["name"], "address": w["address"], "fulfillsOnlineOrders": True}}, mutate=True)
        user_errors(res["locationAdd"], f"Creating warehouse {w['name']}")
        loc_ids[w["name"]] = res["locationAdd"]["location"]["id"]
        print(f"created warehouse {w['name']}")
    stocked = {loc for p in brand["products"] for v in p["variants"] for loc in v["stock"]}
    to_ship = sorted(stocked - shipped)
    if to_ship and general:
        profile_id, group_id = general
        res = gql(store, M_SHIPPING, {"id": profile_id, "profile": {"locationGroupsToUpdate": [
            {"id": group_id, "locationsToAdd": [loc_ids[n] for n in to_ship]}]}}, mutate=True)
        user_errors(res["deliveryProfileUpdate"], "Adding warehouses to shipping")
        print(f"added to general shipping profile: {', '.join(to_ship)}")
    for p in brand["products"]:
        res = gql(store, M_PRODUCT, {"input": product_input(brand, p, products[p["handle"]], loc_ids)}, mutate=True)
        user_errors(res["productSet"], f"Saving product {p['handle']}")
        pid = res["productSet"]["product"]["id"]
        print(f"{'updated' if products[p['handle']] else 'created'} product {p['handle']}")
        if ONLINE_STORE in pubs:
            pub = gql(store, M_PUBLISH, {"id": pid, "pub": pubs[ONLINE_STORE]}, mutate=True)
            user_errors(pub["publishablePublish"], f"Publishing {p['handle']}")


# ---------- verify ----------

Q_VERIFY = """query($q: String!, $pub: ID!) { products(first: 1, query: $q) { nodes {
  handle status publishedOnPublication(publicationId: $pub)
  variants(first: 100) { nodes { sku price inventoryItem { tracked requiresShipping
    measurement { weight { value unit } }
    inventoryLevels(first: 50) { nodes { location { name } quantities(names: ["available"]) { quantity } } } } } } } } }"""


def verify(brand):
    store = brand["store"]
    pubs = {p["name"]: p["id"] for p in gql(store, Q_PUBLICATIONS)["publications"]["nodes"]}
    unit = brand.get("weight_unit", "GRAMS")
    shipped = {l["name"] for prof in gql(store, Q_SHIPPING)["deliveryProfiles"]["nodes"]
               for grp in prof["profileLocationGroups"] if grp["locationGroupZones"]["nodes"]
               for l in grp["locationGroup"]["locations"]["nodes"]}
    rows, ok = [], True
    for p in brand["products"]:
        found = gql(store, Q_VERIFY, {"q": f"handle:{p['handle']}", "pub": pubs.get(ONLINE_STORE, "gid://shopify/Publication/0")})["products"]["nodes"]
        live = found[0] if found and found[0]["handle"] == p["handle"] else None
        checks = [("listed", bool(live))]
        if live:
            checks += [("active", live["status"] == "ACTIVE"), ("published", bool(live["publishedOnPublication"]))]
            by_sku = {v["sku"]: v for v in live["variants"]["nodes"]}
            for v in p["variants"]:
                got = by_sku.get(v["sku"])
                if not got:
                    checks.append((f"{v['sku']} exists", False))
                    continue
                item = got["inventoryItem"]
                w = (item["measurement"] or {}).get("weight") or {}
                levels = {l["location"]["name"]: l["quantities"][0]["quantity"] for l in item["inventoryLevels"]["nodes"]}
                checks += [
                    (f"{v['sku']} price", float(got["price"]) == float(v["price"])),
                    (f"{v['sku']} weight", w.get("unit") == unit and abs(float(w.get("value") or 0) - float(v["weight"])) < 0.01),
                    (f"{v['sku']} ships", item["tracked"] and item["requiresShipping"]),
                    (f"{v['sku']} stock", all(levels.get(loc) == q for loc, q in v["stock"].items())),
                    (f"{v['sku']} shipping", all(loc in shipped for loc in v["stock"])),
                ]
        failed = [name for name, passed in checks if not passed]
        ok &= not failed
        rows.append((p["handle"], "PASS" if not failed else "FAIL: " + ", ".join(failed)))
    width = max(len(r[0]) for r in rows)
    for handle, result in rows:
        print(f"{handle.ljust(width)}  {result}")
    return ok


# ---------- entry ----------

def main():
    args = sys.argv[1:]
    if len(args) < 2 or args[0] not in {"check", "plan", "apply", "verify"}:
        raise SystemExit(__doc__)
    cmd, path = args[0], Path(args[1])
    brand = json.loads(path.read_text(encoding="utf-8"))
    gaps = check(brand)
    if gaps:
        print("Data file has gaps. Ask the brand for these, never guess:")
        print("\n".join(f"- {g}" for g in gaps))
        raise SystemExit(1)
    if cmd == "check":
        print(f"OK: {len(brand['warehouses'])} warehouses, {len(brand['products'])} products, "
              f"{sum(len(p['variants']) for p in brand['products'])} variants")
    elif cmd == "plan":
        print(json.dumps(make_plan(brand), indent=2))
    elif cmd == "apply":
        if "--yes" not in args:
            raise SystemExit("apply changes the store. Show the plan, get a yes, then re-run with --yes.")
        apply(brand)
        raise SystemExit(0 if verify(brand) else 2)
    elif cmd == "verify":
        raise SystemExit(0 if verify(brand) else 2)


if __name__ == "__main__":
    main()
