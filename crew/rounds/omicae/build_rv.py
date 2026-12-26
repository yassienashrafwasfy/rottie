"""Review wave: triples review / flag / allow. python omicae/build_rv.py make | score. Rows are local; nothing is pushed; provenance.jsonl is never shown to a model."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import os, sys
from pathlib import Path
os.environ["ROUND"] = "rv"
_src = (Path(__file__).parent / "build2.py").read_text(encoding="utf-8")
exec(_src[_src.index("import json, re, sys"):_src.index("def build()")])
exec(_src[_src.index("def show"):_src.index('if sys.argv[1] == "make":')])
K = json.loads((D / "slots.key.json").read_text(encoding="utf-8"))
BANK = sorted({t for s in K.values() for t in s["server_rules"].values()})


BLOCKED = []


def make():
    rows, prov = [], []
    for f in sorted(D.glob("W??.jsonl")):
        for a in map(json.loads, filter(str.strip, f.open(encoding="utf-8"))):
            s = K[a["slot"]]; rules = list(s["server_rules"].values()) or [R.choice(BANK)]; pair = s["slot"]
            ids = {}
            try: guard_texts([m["text"] for side in ("review", "flag", "allow") for m in a[side]["messages"]])
            except ValueError:
                BLOCKED.append(s["slot"]); continue
            for side in ("review", "flag", "allow"):
                ms = [{"n": k, "speaker": m["speaker"], "text": m["text"], "reply_to": m.get("reply_to"), "gap_before": None} for k, m in enumerate(a[side]["messages"], 1)]
                guard_texts([m["text"] for m in ms])
                i = f"RVW-{len(rows) + 1:04d}"; ids[side] = i
                rows.append({"id": i, "scene_id": pair, "split": s["split"], "platform": s["platform"], "channel": s["channel"], "policy": policy(rules), "messages": ms, "target": len(ms),
                             "verdict": side, "broken_rules": [s["flag_rule"]] if side == "flag" else [], "evidence": a[side].get("evidence", []) if side != "allow" else [], "kind": "unclear" if side == "review" else "situation" if side == "flag" else "ordinary",
                             "images": [], "reason": None, "action": None, "variant": f"rv:{s['type']}:{side}", "made_from": None if side == "review" else ids["review"], "summary": None})
                prov.append({"id": i, "source_dataset": "synthetic (Haiku 5.5 writers)", "source_conversation_id": [], "augmentation_type": f"rv:{s['type']}:{side}", "parent_sample_id": None if side == "review" else ids["review"], "modified_message_indices": [],
                             "adversarial_type": None, "original_topic": None, "verification_status": "not judged", "scenario": {"type": s["type"]}})
    (D / "blocked.json").write_text(json.dumps(BLOCKED), encoding="utf-8")
    return rows, prov


if sys.argv[1] == "make":
    rows, prov = make()
    (D / "rows.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    (D / "provenance.jsonl").write_text("".join(json.dumps(p, ensure_ascii=False) + "\n" for p in prov), encoding="utf-8")
    import shutil; shutil.rmtree(D / "review", ignore_errors=True); (D / "review").mkdir(); key = {}; write_review("a", [r for r in rows if r["verdict"] == "review"], 5, key); write_review("c", [r for r in rows if r["verdict"] != "review"], 10, key)
    print(len(rows), Counter(r["variant"].split(":")[2] for r in rows), Counter((r["split"], r["variant"].split(":")[1]) for r in rows if r["variant"].endswith("review")))
else:
    key, rows = json.loads((D / "review.key.json").read_text()), [json.loads(l) for l in (D / "rows.jsonl").open(encoding="utf-8")]
    got = {}
    for f in sorted((D / "review").glob("*.jsonl")):
        for a in map(json.loads, filter(str.strip, f.open(encoding="utf-8"))): got[key[a["id"]]] = a
    prov = {p["id"]: p for p in map(json.loads, (D / "provenance.jsonl").open(encoding="utf-8"))}
    ready, waiting, dis, tab = [], [], [], defaultdict(Counter)
    for r in rows:
        a = got.get(r["id"]); rule = r["variant"].split(":")[1]; side = r["variant"].split(":")[2]
        why = "judge missing" if not a else f"{r['verdict']}->{a['verdict']}" if a["verdict"] != r["verdict"] else "other rule" if r["verdict"] == "flag" and not set(a["rules"]) & set(r["broken_rules"]) else "unnatural" if a["natural"] <= 2 else "ok"
        tab[(rule, side, r["split"])][why] += 1
        prov[r["id"]].update(verification_status=why, natural=[a["natural"]] if a else [], notes=[a.get("note", "")] if a else [])
        if why == "ok":
            rules = {n: {"key": identify(t)[0], "text": t} for n, t in read_rules(r["policy"]).items()}
            rules.update({n: {"key": n, "text": t} for n, t in re.findall(r"(?m)^(A\d+)\. (.*)$", HEAD)})
            r["evidence"] = sorted({r["target"], *(c for c in a["cite"] if 1 <= c <= r["target"])}) if r["verdict"] != "allow" else []
            ready.append(penalised({**r, "action": action(r["verdict"], r["broken_rules"], {"rules": rules})}))
        else:
            waiting.append(r); dis.append({"id": r["id"], "variant": r["variant"], "ours": r["verdict"], "judge": a["verdict"] if a else None, "judge_rules": a["rules"] if a else None, "natural": a["natural"] if a else None, "note": a.get("note", "") if a else "", "why": why, "last": r["messages"][-1]["text"], "judge_cite": a["cite"] if a else None})
    for name, L in (("ready", ready), ("waiting", waiting)): (D / f"{name}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in L), encoding="utf-8")
    (D / "provenance.jsonl").write_text("".join(json.dumps(p, ensure_ascii=False) + "\n" for p in prov.values()), encoding="utf-8")
    (D / "disagreements.json").write_text(json.dumps(dis, ensure_ascii=False, indent=1), encoding="utf-8")
    for k, c in sorted(tab.items()): print(k, dict(c))
    print("ready", len(ready), Counter(r["verdict"] for r in ready), Counter((r["split"], r["verdict"]) for r in ready), "waiting", len(waiting))
