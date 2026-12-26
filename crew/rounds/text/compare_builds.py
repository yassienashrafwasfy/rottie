"""compare_builds.py OLD NEW: two builds may differ only in kind and in the medium and origin of pictures."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import sys
from collections import Counter
import pyarrow.parquet as pq
old, new = sys.argv[1:]
seen, bad, kinds = Counter(), 0, Counter()
def load(folder, split):
    t = pq.read_table(f"{folder}/{split}.parquet")
    return {r["id"]: r for r in t.drop_columns(["image"]).to_pylist()}, dict(zip(t["id"].to_pylist(), [hash(x["path"]) if x else None for x in t["image"].to_pylist()]))
for split in ("train", "development"):
    (a, pa_), (b, pb) = load(old, split), load(new, split)
    assert set(a) == set(b) and pa_ == pb, "rows or photos differ"
    for i, r in b.items():
        o = a[i]
        strip = lambda x: {**{k: v for k, v in x.items() if k != "kind"}, "images": [{k: v for k, v in p.items() if k not in ("medium", "origin")} for p in x["images"] or []]}
        bad += strip(o) != strip(r) or (not r["images"] and o["kind"] != r["kind"])
        if not r["made_from"]:
            if r["images"]:
                kinds[r["kind"], r["verdict"]] += 1
            for p in r["images"]:
                assert p["medium"] and p["origin"], i
                seen[p["medium"], p["origin"]] += 1
print("rows changed elsewhere:", bad)
for k, v in sorted(seen.items()): print("  picture", *k, v)
for k in sorted({k for k, _ in kinds}): print("  kind", k, {v: kinds[k, v] for v in ("allow", "flag", "review")})
sys.exit(bool(bad))
