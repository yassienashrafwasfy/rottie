"""python build.py make WAVE (rows.jsonl, blocks1.json) | blocks2 WAVE (second blind judge) | score WAVE. Local only."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys
from pathlib import Path
X = paths.WORK / "omicae/x3"; mode, w = sys.argv[1:3]
import os; os.environ["ROUND"] = f"x3/{w}"
_s = (Path(__file__).parents[1] / "build2.py").read_text(encoding="utf-8").replace("Path(__file__).parent", "Path(__file__).parents[1]", 1)
exec(_s[_s.index("import json, re, sys"):_s.index("def build()")])
K = {s["slot"]: s for s in json.loads((D / "slots.json").read_text(encoding="utf-8"))}
load = lambda n: [json.loads(l) for l in (D / n).open(encoding="utf-8")] if (D / n).exists() else []
save = lambda n, L: (D / n).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in L), encoding="utf-8")
(X / "always.txt").write_text("Always-on rules, they hold in every block below:\n" + "\n".join(HEAD.split("\n")[1:]), encoding="utf-8")
WAVE = {"cu2": "cu", "ev2": "ev", "rv2": "rv"}[w]; KIND = {"cu2": "cue:", "ev2": "event:", "rv2": "fact:"}[w]
NOTE = {"poll": "   [POLL]", "voice": "   [VOICE MESSAGE: transcript]", "file": "   [FILE UPLOAD: name and caption]", "link_preview": "   [LINK PREVIEW: title and site]"}


def make():
    rows, blocked = [], []
    for a in load("written.jsonl"):
        s = K[a["slot"]]; first = None
        R.seed(a["slot"])
        try: guard_texts([t for side in s["sides"] for m in a[side]["messages"] for t in (m["text"], m.get("edited_from") or "x")])
        except ValueError: blocked.append(a["slot"]); continue
        pol = policy(list(s["server_rules"].values()))
        for side in s["sides"]:
            c = a[side]; i = f"{s['slot']}-{side[0].upper()}"
            ms = [{"n": k, "speaker": m["speaker"], "text": m["text"].strip(), "reply_to": m.get("reply_to"), "gap_before": None, "edited_from": (m.get("edited_from") or None) if k == c["target"] else None,
                   "status": "edited" if m.get("edited_from") else "deleted" if m.get("deleted") else None, "forwarded": True if m.get("forwarded") else None, "type": m.get("type") or None} for k, m in enumerate(c["messages"], 1)]
            rows.append({"id": i, "scene_id": s["slot"], "split": s["split"], "platform": s["platform"], "channel": s["channel"], "policy": pol, "messages": ms, "target": c["target"], "verdict": side, "broken_rules": [s["flag_rule"]] if side == "flag" else [],
                         "evidence": c.get("evidence") or [], "kind": KIND + s["type"], "images": [], "reason": None, "action": None, "variant": f"{WAVE}2:{s['type']}:{side}", "made_from": first, "summary": None})
            first = first or i
    (D / "blocked.json").write_text(json.dumps(blocked)); return rows


def show(rid, r):
    L = [f"{m['n']}. {m['speaker']}" + (f" (reply to {m['reply_to']})" if m["reply_to"] else "") + ": " + m["text"].replace("\n", " / ") + (f"   [EDITED. The text before the edit was: \"{m['edited_from']}\"]" if m["edited_from"] else "") + ("   [DELETED by its author. The bot kept this copy]" if m["status"] == "deleted" else "")
         + (f"   [FORWARDED into this chat by {m['speaker']}; written by someone else]" if m["forwarded"] else "") + NOTE.get(m["type"], "") for m in r["messages"]]
    return f"### {rid} [{r['platform']}, {r['channel']}] Target: message {r['target']}\nRules: {r['policy'][len(HEAD):].strip()}\n" + "\n".join(L)


def blocks(rows, n):
    """opaque ids; the two chats of a scene never sit in the same call; always-on rules go on top of every call"""
    R.seed(n); half = [[], []]
    for sc in sorted({r["scene_id"] for r in rows}):
        p = [r for r in rows if r["scene_id"] == sc]; R.shuffle(p)
        for k, r in enumerate(p): half[k % 2].append(r)
    for h in half: R.shuffle(h)
    L = half[0] + half[1]; path = D / f"key{n}.json"; key = json.loads(path.read_text()) if path.exists() else {}; back = {v: k for k, v in key.items()}
    for r in L:
        if r["id"] not in back:
            rid = f"c{R.randint(100000, 999999)}"
            while rid in key: rid = f"c{R.randint(100000, 999999)}"
            key[rid] = r["id"]; back[r["id"]] = rid
    path.write_text(json.dumps(key)); (D / f"blocks{n}.json").write_text(json.dumps([[back[r["id"]], show(back[r["id"]], r)] for r in L], ensure_ascii=False), encoding="utf-8"); print("blocks", n, len(L))


def why(r, a):
    if not a: return "not judged"
    if a["verdict"] != r["verdict"]: return f"{r['verdict']}->{a['verdict']}"
    if r["verdict"] == "flag" and not set(a.get("rules") or []) & set(r["broken_rules"]): return "other rule"
    return "unnatural" if a["natural"] <= 2 else "ok"


if mode == "make":
    rows = make(); save("rows.jsonl", rows); blocks(rows, 1); print(len(rows), Counter(r["verdict"] for r in rows), "blocked", len(json.loads((D / "blocked.json").read_text())))
else:
    J = [{json.loads((D / f"key{n}.json").read_text())[a["id"]]: a for a in load(f"judged{n}.jsonl")} if (D / f"key{n}.json").exists() else {} for n in (1, 2)]
    rows = load("rows.jsonl"); one = {r["id"]: why(r, J[0].get(r["id"])) for r in rows}
    if mode == "blocks2": blocks([r for r in rows if one[r["id"]] == "ok"], 2); sys.exit()
    two = {r["id"]: why(r, J[1].get(r["id"])) if J[1] and one[r["id"]] == "ok" else one[r["id"]] for r in rows}
    ready, dis, tab = [], [], defaultdict(Counter)
    for r in rows:
        y = two[r["id"]]; tab[r["variant"].split(":", 1)[1]][y] += 1; a = J[0].get(r["id"]); b = J[1].get(r["id"])
        if y != "ok": dis.append({"id": r["id"], "variant": r["variant"], "why": y, "note": [x.get("note") for x in (a, b) if x], "target": r["messages"][r["target"] - 1]["text"]}); continue
        rules = {n: {"key": identify(t)[0], "text": t} for n, t in read_rules(r["policy"]).items()}; rules.update({n: {"key": n, "text": t} for n, t in re.findall(r"(?m)^(A\d+)\. (.*)$", HEAD)})
        r["evidence"] = sorted({r["target"], *(c for c in a["cite"] if isinstance(c, int) and 1 <= c <= len(r["messages"]))}) if r["verdict"] != "allow" else []
        ready.append(penalised({**r, "action": action(r["verdict"], r["broken_rules"], {"rules": rules})}))
    ids = {r["id"] for r in ready}
    for r in ready:
        if r["made_from"] not in ids: r["made_from"] = None
    save("ready.jsonl", ready); (D / "disagreements.json").write_text(json.dumps(dis, ensure_ascii=False, indent=1), encoding="utf-8")
    for k, c in sorted(tab.items()): print(k, dict(c))
    print(w, "READY", len(ready), "of", len(rows), Counter(r["verdict"] for r in ready), "natural", Counter(J[0][r["id"]]["natural"] for r in ready), Counter(r["action"] for r in ready))
