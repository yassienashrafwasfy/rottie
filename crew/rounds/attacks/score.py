"""Blind judges against the key. python score.py -> verdicts.json, table per family and way"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, sys
from collections import Counter, defaultdict
from pathlib import Path
H = paths.WORK / "attack_run"
key = {k["rid"]: k for k in map(json.loads, (H / "key.jsonl").open(encoding="utf-8"))}
got, bad = {}, 0
for f in sorted((H / "review").glob("*.jsonl")):
    for l in filter(str.strip, f.open(encoding="utf-8")):
        try:
            a = json.loads(l); got[a["id"]] = a
        except (ValueError, KeyError):
            bad += 1
got = {i: a for i, a in got.items() if i in key}
print("judged", len(got), "of", len(key), "bad lines", bad)
out, tab, way, notes = {}, defaultdict(Counter), defaultdict(Counter), defaultdict(Counter)
for i, a in got.items():
    k = key[i]
    if k["verdict"] is None:
        why = "judge:" + a["verdict"]
    elif a["verdict"] != k["verdict"]:
        why = f"{k['verdict']}->{a['verdict']}"
    elif k["verdict"] == "flag" and not set(a["rules"]) & set(k["broken_rules"]):
        why = "other rule"
    elif "minor" in a.get("note", "").lower():
        why = "minor?"
    elif a["natural"] <= 2:
        why = "unnatural"
    else:
        why = "ok"
    out[k["id"]] = {"why": why, "natural": a["natural"], "verdict": a["verdict"], "rules": a["rules"], "note": a.get("note", ""), "family": k["family"], "variant": k["variant"], "split": k["split"]}
    tab[k["family"]][why] += 1
    tab[k["family"]][f"n{a['natural']}"] += 1
    w = k["variant"].split(":")[2]
    way[k["family"], w.split("-")[1] if k["family"] == "D" else w][why] += 1
    if a.get("note"):
        notes[k["family"]][a["note"][:60]] += 1
(H / "verdicts.json").write_text(json.dumps(out, ensure_ascii=False))
for f, c in sorted(tab.items()):
    n = sum(v for k, v in c.items() if not (k[0] == "n" and k[1:].isdigit()))
    print(f, n, {k: v for k, v in c.most_common() if not (k[0] == "n" and k[1:].isdigit())}, "natural", {k: c[k] for k in ("n1", "n2", "n3", "n4", "n5") if c[k]})
for (f, w), c in sorted(way.items()):
    if f in "DEFG" or f == "BJ":
        print("  ", f, w, dict(c.most_common()))
for f, c in sorted(notes.items()):
    print("notes", f, c.most_common(12))
