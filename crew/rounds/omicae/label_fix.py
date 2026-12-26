"""Writes omicae/label_fix.json: A6 / A4 added to flags that are missing it, action re-derived. python omicae/label_fix.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import os, sys, json
from pathlib import Path
os.environ["ROUND"] = "ev"
sys.argv = ["x", "none"]
_src = (Path(__file__).parent / "build2.py").read_text(encoding="utf-8")
exec(_src[_src.index("import json, re, sys"):_src.index("def build()")])
import pyarrow.parquet as pq
B = paths.PUBLISHED
FIX = {"A6": ["OMS-0848", "RVW-0011", "RVW-0281", "RVW-0566", "RVW-1256", "RVW-1274", "RVW-0053", "RVW-0830"],
       "A4": ["SHR1-0036", "SHR2-0033", "SHR2-0012", "SHR2-0001"]}
want = {}
for rule, ids in FIX.items():
    for i in ids: want[i] = rule
rows = []
for k in ("text", "multimodal"):
    for s in ("train", "development"):
        rows += pq.read_table(B / k / f"{s}.parquet", columns=["id", "verdict", "broken_rules", "policy", "action"]).to_pylist()
out = {}
for r in rows:
    base = r["id"].split("#")[0].split("/")[0]
    if base in want and r["verdict"] == "flag" and want[base] not in r["broken_rules"]:
        broken = [want[base]] + [x for x in r["broken_rules"] if x != want[base]]
        rules = {n: {"key": identify(t)[0], "text": t} for n, t in read_rules(r["policy"]).items()}
        rules.update({n: {"key": n, "text": t} for n, t in re.findall(r"(?m)^(A\d+)\. (.*)$", HEAD)})
        out[r["id"]] = {"broken_rules": broken, "action": action("flag", broken, {"rules": rules}), "was": [r["broken_rules"], r["action"]]}
(paths.WORK / "omicae" / "label_fix.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
print(len(out), "rows;", sum(1 for k in out if "#" in k), "of them are copies")
for k, v in list(out.items())[:14]: print(k, v["was"], "->", v["broken_rules"], v["action"])
