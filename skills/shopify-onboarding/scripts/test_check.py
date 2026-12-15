"""Run: python scripts/test_check.py  (no store access needed)"""
import copy
import json
from pathlib import Path

from onboard import check

sample = json.loads((Path(__file__).parent.parent / "brands" / "sample-brand.json").read_text(encoding="utf-8"))
assert check(sample) == [], check(sample)

broken = copy.deepcopy(sample)
tee = broken["products"][0]["variants"]
del tee[0]["weight"]
tee[1]["stock"] = {"North Warehouse": 5, "East Warehouse": -3}
broken["products"][1]["variants"][0]["sku"] = "SB-TEE-M"
broken["warehouses"][1]["address"].pop("zip")
gaps = "\n".join(check(broken))
for expected in ("missing 'zip'", "missing 'weight'", "unknown warehouse 'North Warehouse'", "must be a whole number", "duplicate SKU"):
    assert expected in gaps, f"{expected!r} not reported:\n{gaps}"
print("ok")
