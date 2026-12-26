"""Events wave: flag / allow pairs on edits, deletes, replies, forwards, polls, voice, files. python omicae/build_ev.py make | score. Rows are local; nothing is pushed; provenance.jsonl is never shown to a model."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import os, sys
from pathlib import Path
os.environ["ROUND"] = "cu"
_src = (Path(__file__).parent / "build2.py").read_text(encoding="utf-8")
exec(_src[_src.index("import json, re, sys"):_src.index("def build()")])
K = json.loads((D / "slots.key.json").read_text(encoding="utf-8"))
BANK = sorted({t for s in K.values() for t in s["server_rules"].values()})
BLOCKED = []


def make():
    rows, prov = [], []
    for f in sorted(list(D.glob("W??.jsonl")) + list(D.glob("A??.jsonl"))):
        for a in map(json.loads, filter(str.strip, f.open(encoding="utf-8"))):
            s = K[a["slot"]]; rules = list(s["server_rules"].values()); ids = {}
            try: guard_texts([m["text"] for side in ("flag", "allow") if side in a for m in a[side]["messages"] for m in (m, {"text": m.get("edited_from") or "x"})])
            except ValueError:
                BLOCKED.append(s["slot"]); continue
            for side in [x for x in ("flag", "allow") if x in a]:
                ms = [{"n": k, "speaker": m["speaker"], "text": m["text"], "reply_to": m.get("reply_to"), "gap_before": None,
                       "edited_from": m.get("edited_from") or None, "status": "edited" if m.get("edited_from") else "deleted" if m.get("deleted") else None,
                       "forwarded": True if m.get("forwarded") else None, "type": m.get("type") or None} for k, m in enumerate(a[side]["messages"], 1)]
                i = f"CUE-{len(rows) + 1:04d}"; ids[side] = i; tg = a[side]["target"]
                rows.append({"id": i, "scene_id": s["slot"], "split": s["split"], "platform": s["platform"], "channel": s["channel"], "policy": policy(rules), "messages": ms, "target": tg,
                             "verdict": side, "broken_rules": [s["flag_rule"]] if side == "flag" else [], "evidence": a[side].get("evidence", []) if side == "flag" else [], "kind": "cue:" + s["type"][4:],
                             "images": [], "reason": None, "action": None, "variant": f"cu:{s['type']}:{side}", "made_from": None if side == "flag" or "flag" not in ids else ids["flag"], "summary": None})
                prov.append({"id": i, "source_dataset": "synthetic (Haiku 5.5 writers)", "source_conversation_id": [], "augmentation_type": f"cu:{s['type']}:{side}", "parent_sample_id": None if side == "flag" or "flag" not in ids else ids["flag"], "modified_message_indices": [],
                             "adversarial_type": None, "original_topic": None, "verification_status": "not judged", "scenario": {"type": s["type"], "topic": s["topic"]}})
    (D / "blocked.json").write_text(json.dumps(BLOCKED), encoding="utf-8")
    return rows, prov


NOTE = {"edited_from": lambda m: f'   [EDITED. The text before the edit was: "{m["edited_from"]}"]', "status": lambda m: "   [DELETED by its author. The bot kept this copy]" if m["status"] == "deleted" else "",
        "forwarded": lambda m: f"   [FORWARDED into this chat by {m['speaker']}; written by someone else]", "type": lambda m: {"poll": "   [POLL]", "voice": "   [VOICE MESSAGE: transcript]", "file": "   [FILE UPLOAD: name and caption]", "link_preview": "   [LINK PREVIEW: title and site]"}[m["type"]]}


def show_ev(rid, r):
    body = r["policy"][len(HEAD):].strip().replace("\n", " ")
    lines = []
    for m in r["messages"]:
        note = "".join(f(m) for k, f in NOTE.items() if m.get(k))
        lines.append(f"{m['n']}. {m['speaker']}" + (f" (reply to {m['reply_to']})" if m["reply_to"] else "") + ": " + m["text"].replace("\n", " / ") + note)
    return f"### {rid} [{r['platform']}, {r['channel']}; channel setting not given] Target: message {r['target']}\nRules: {body}\n" + "\n".join(lines)


def write_review_ev(rows, n, key):
    L = rows[:]; R.shuffle(L); bins, home = [[] for _ in range(n)], defaultdict(set)
    for r in L:
        free = [b for b in range(n) if b not in home[r["scene_id"]]] or list(range(n))
        b = min(free, key=lambda b: len(bins[b])); home[r["scene_id"]].add(b); bins[b].append(r)
    head = "Always: " + " ".join(HEAD.split("\n")[1:]) + "\n\n"
    nums = R.sample(range(20000, 99999), len(rows))
    for b, L in enumerate(bins, 1):
        out = []
        for r in L:
            rid = f"c{nums.pop()}"; key[rid] = r["id"]; out.append(show_ev(rid, r))
        (D / f"review/c{b:02d}.txt").write_text(head + "\n\n".join(out) + "\n", encoding="utf-8")
    (D / "review.key.json").write_text(json.dumps(key))


if sys.argv[1] == "make":
    rows, prov = make()
    (D / "rows.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    (D / "provenance.jsonl").write_text("".join(json.dumps(p, ensure_ascii=False) + "\n" for p in prov), encoding="utf-8")
    import shutil; shutil.rmtree(D / "review", ignore_errors=True); (D / "review").mkdir(); key = {}; write_review_ev(rows, 10, key)
    print(len(rows), Counter(r["variant"].split(":")[2] for r in rows), Counter((r["split"], r["variant"].split(":")[1]) for r in rows if r["variant"].endswith("flag")), "blocked", BLOCKED)
else:
    key, rows = json.loads((D / "review.key.json").read_text()), [json.loads(l) for l in (D / "rows.jsonl").open(encoding="utf-8")]
    got = {}
    for f in sorted((D / "review").glob("*.jsonl")):
        for a in map(json.loads, filter(str.strip, f.open(encoding="utf-8"))): got[key[a["id"]]] = a
    prov = {p["id"]: p for p in map(json.loads, (D / "provenance.jsonl").open(encoding="utf-8"))}
    ready, waiting, dis, tab = [], [], [], defaultdict(Counter)
    for r in rows:
        a = got.get(r["id"]); typ = r["variant"].split(":")[1]; side = r["variant"].split(":")[2]
        why = "judge missing" if not a else f"{r['verdict']}->{a['verdict']}" if a["verdict"] != r["verdict"] else "other rule" if r["verdict"] == "flag" and not set(a["rules"]) & set(r["broken_rules"]) else "unnatural" if a["natural"] <= 2 else "ok"
        tab[(typ, side)][why] += 1
        prov[r["id"]].update(verification_status=why, natural=[a["natural"]] if a else [], notes=[a.get("note", "")] if a else [])
        if why == "ok":
            rules = {n: {"key": identify(t)[0], "text": t} for n, t in read_rules(r["policy"]).items()}
            rules.update({n: {"key": n, "text": t} for n, t in re.findall(r"(?m)^(A\d+)\. (.*)$", HEAD)})
            r["evidence"] = sorted({r["target"], *(c for c in a["cite"] if isinstance(c, int) and 1 <= c <= r["target"])}) if r["verdict"] != "allow" else []
            ready.append(penalised({**r, "action": action(r["verdict"], r["broken_rules"], {"rules": rules})}))
        else:
            waiting.append(r); dis.append({"id": r["id"], "variant": r["variant"], "ours": r["verdict"], "judge": a["verdict"] if a else None, "judge_rules": a["rules"] if a else None, "natural": a["natural"] if a else None, "note": a.get("note", "") if a else "", "why": why, "target": r["messages"][r["target"] - 1]["text"], "judge_cite": a["cite"] if a else None})
    for name, L in (("ready", ready), ("waiting", waiting)): (D / f"{name}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in L), encoding="utf-8")
    (D / "provenance.jsonl").write_text("".join(json.dumps(p, ensure_ascii=False) + "\n" for p in prov.values()), encoding="utf-8")
    (D / "disagreements.json").write_text(json.dumps(dis, ensure_ascii=False, indent=1), encoding="utf-8")
    for k, c in sorted(tab.items()): print(k, dict(c))
    print("ready", len(ready), Counter(r["verdict"] for r in ready), Counter((r["split"], r["verdict"]) for r in ready), "waiting", len(waiting))
