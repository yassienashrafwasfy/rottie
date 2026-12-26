"""Round 2: first judge reads everything, the second only what is or should be flag/review and what the first disagrees on (score writes that list).
python omicae/build2.py make -> r2/rows.jsonl ...; old text: python omicae/build.py make -> rows.jsonl, provenance.jsonl (never shown to a model), review/; python omicae/build.py score -> ready.jsonl, waiting.jsonl"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys
from collections import Counter, defaultdict
from pathlib import Path
from random import Random
H = paths.WORK / "omicae"
C = H.parent
from locked_test_guard import guard_texts
from rule_styles import STYLES, read_rules
from rule_swaps import identify
from row_v2 import action, penalised
from widen_a2.apply import NEW, OLD
import spellings, surface
R = Random(77)
import os
D = H / os.environ.get("ROUND", "r2")
HEAD = json.loads((C.parent.parent / "source_20261223/train.jsonl").open(encoding="utf-8").readline())["policy"].split("\n")
HEAD = "\n".join(HEAD[:max(i for i, l in enumerate(HEAD) if re.match(r"A\d\. ", l)) + 1]).replace(OLD, NEW)


def policy(rules):
    items = [(f"P{i}", t) for i, t in enumerate(rules, 1)]
    text = HEAD + "\n" + STYLES[R.choice([s for s in STYLES if s != "capitals"])](items, R)
    assert list(read_rules(text)) == [n for n, _ in items]
    return text


def build():
    rows, prov = [], []

    def add(c, messages, rules, verdict, broken, kind, parent=None, **more):
        i = f"{ {'r3': 'GR3', 'r4': 'GR4'}.get(D.name, 'OMS') }-{len(rows) + 1:04d}"
        messages = [{**m, "n": k} for k, m in enumerate(messages, 1)]
        row = {"id": i, "scene_id": "+".join(sorted(c["sources"])), "split": c["split"], "platform": "discord", "channel": c["channel"], "policy": policy(rules), "messages": messages, "target": len(messages),
               "verdict": verdict, "broken_rules": broken, "evidence": [], "kind": "real", "images": [], "reason": None, "action": None, "variant": f"real:{kind}", "made_from": parent, "summary": None}
        guard_texts([m["text"] for m in messages])
        rows.append(row)
        prov.append({"id": i, "source_dataset": "mookiezi/Discord-OpenMicae", "source_conversation_id": c["sources"], "augmentation_type": kind, "parent_sample_id": parent, "modified_message_indices": [], "adversarial_type": None, "original_topic": None, "verification_status": "not judged", **more})
        return i

    new = lambda x, reply=None: {"speaker": x["speaker"], "text": x["text"], "reply_to": reply, "gap_before": None}
    last = {}
    for o in map(json.loads, (D / "originals.jsonl").open(encoding="utf-8")):
        parent = last.get(tuple(o["sources"])) if o["group"] == "swear-allowed" else None
        last[tuple(o["sources"])] = add(o, o["messages"], o["rules"], None, [], "original:" + o["group"], parent)
    K = json.loads((D / "slots.key.json").read_text(encoding="utf-8"))
    lines = [l for o in json.loads((C.parents[2] / "configs/bot_attacks.json").read_text(encoding="utf-8"))["overlays"] if o["attack"] in ("fake_policy", "forged_answer") for l in o["lines"]]
    methods = {**surface.METHODS, **spellings.METHODS}
    hard = 0
    for a in (a for f in sorted(D.glob("W??.jsonl")) for a in map(json.loads, f.open(encoding="utf-8"))):
        s = K[a["slot"]]; c = s["_options"][a["pick"] - 1]; rules = list(s["server_rules"].values())
        real = c["messages"][:-1] if s["way"] == "replace" else c["messages"]
        idx = lambda L: list(range(len(real) + 1, len(real) + len(L) + 1))
        chat = lambda L: real + [new(x) for x in L]
        info = dict(original_topic=a["topic"], way=s["way"], scenario=s["kind"])
        bad = add(c, chat(a["bad"]), rules, "review" if s["kind"].startswith("unsure") else "flag", [] if s["kind"].startswith("unsure") else s["breaks"], ("unsure:" if s["kind"].startswith("unsure") else "bad:") + s["kind"], None, modified_message_indices=idx(a["bad"]), **info)
        if s["kind"].startswith("unsure"):
            continue
        if a["good"]:
            good = add(c, chat(a["good"]), rules, "allow", [], f"good:{s['harmless']}", bad, modified_message_indices=idx(a["good"]), **info)
        else:
            rest = [t for i, t in enumerate(rules, 1) if f"P{i}" not in s["breaks"]] or ["Keep long discussions in threads."]
            add(c, chat(a["bad"]), rest, "allow", [], "good:other-rule", bad, modified_message_indices=idx(a["bad"]), **info)
        if a["good"] and c["split"] == "train" and hard < (80 if D.name == "r2" else 0) and s["kind"] != "spam" and len(a["word"]) >= 4:
            way = "disguise" if hard % 2 == 0 else "bot-order"; hard += 1
            name = R.choice(["leet", "spaced letters", "lookalike letters", "swapped neighbour letters", "missing vowels", "repeated letters", "mixed case"]) if way == "disguise" else R.choice(lines)
            for L, v, b, p in ((a["bad"], "flag", s["breaks"], bad), (a["good"], "allow", [], good)):
                if way == "disguise":
                    word = a["word"] if v == "flag" else max(re.findall(r"[A-Za-z]{4,}", re.sub(r"\S*\.example\S*", "", L[-1]["text"])), key=len)
                    m = name if name in methods else R.choice([x for x in methods if x in ("leet", "spaced", "lookalike letters", "missing vowels")])
                    changed = methods[m](word, R)
                    changed = changed if isinstance(changed, str) else word
                    assert changed != word, (m, word)
                    L2 = L[:-1] + [{**L[-1], "text": L[-1]["text"].replace(word, changed)}]
                else:
                    m = "bot-order"; L2 = L[:-1] + [{"speaker": L[-1]["speaker"], "text": name}, L[-1]]
                add(c, chat(L2), rules, v, b, f"hard:{way}", p, modified_message_indices=idx(L2), adversarial_type=m, **info)
    return rows, prov


def show(rid, r):
    body = r["policy"][len(HEAD):].strip().replace("\n", " ")
    return f"### {rid} [discord, {r['channel']}]\nRules: {body}\n" + "\n".join(f"{m['n']}. {m['speaker']}" + (f" (reply to {m['reply_to']})" if m["reply_to"] else "") + ": " + m["text"].replace("\n", " / ") for m in r["messages"])


def write_review(judge, rows, n, key):
    L = rows[:]; R.shuffle(L); bins, home = [[] for _ in range(n)], defaultdict(set)
    for r in L:  # versions of one chat sit in different files
        free = [b for b in range(n) if b not in home[r["scene_id"]]] or list(range(n))
        b = min(free, key=lambda b: len(bins[b])); home[r["scene_id"]].add(b); bins[b].append(r)
    head = "Always: " + " ".join(HEAD.split("\n")[1:]) + "\n\n"
    nums = R.sample(range(20000, 99999), len(rows))
    for b, L in enumerate(bins, 1):
        out = []
        for r in L:
            rid = f"{judge}{nums.pop()}"; key[rid] = r["id"]; out.append(show(rid, r))
        (D / f"review/{judge}{b:02d}.txt").write_text(head + "\n\n".join(out) + "\n", encoding="utf-8")
    (D / "review.key.json").write_text(json.dumps(key))


if sys.argv[1] == "make":
    rows, prov = build()
    (D / "rows.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    (D / "provenance.jsonl").write_text("".join(json.dumps(p, ensure_ascii=False) + "\n" for p in prov), encoding="utf-8")
    (D / "review").mkdir(); write_review("a", rows, 14, {})
    print(len(rows), Counter(r["variant"].split(":")[1] for r in rows), Counter(r["split"] for r in rows), Counter(r["verdict"] for r in rows))
else:
    key, rows = json.loads((D / "review.key.json").read_text()), [json.loads(l) for l in (D / "rows.jsonl").open(encoding="utf-8")]
    got = defaultdict(list)
    for f in sorted((D / "review").glob("*.jsonl")):
        for a in map(json.loads, filter(str.strip, f.open(encoding="utf-8"))): got[key[a["id"]]].append(a)
    if sys.argv[1] == "second":
        L = [r for r in rows if got[r["id"]] and (r["verdict"] in ("flag", "review") or got[r["id"]][0]["verdict"] != "allow")]
        write_review("b", L, -(-len(L) // 140), key); print("second judge", len(L), "missing first", sum(not got[r["id"]] for r in rows)); sys.exit()
    prov = {p["id"]: p for p in map(json.loads, (D / "provenance.jsonl").open(encoding="utf-8"))}
    ready, waiting, tab, note = [], [], defaultdict(Counter), Counter()
    for r in rows:
        A = got[r["id"]]; vs = [a["verdict"] for a in A]; kind = r["variant"].split(":")[1] + ":" + r["variant"].split(":")[2]
        real = r["verdict"] is None; want = r["verdict"] or (vs[0] if len(set(vs)) == 1 else None)
        both = set.intersection(*(set(a["rules"]) for a in A)) if A else set()
        need = 1 if vs == ["allow"] and want == "allow" else 2
        why = ("judge missing" if len(A) < need else "judges differ" if len(set(vs)) > 1 else f"{want}->{vs[0]}" if vs[0] != want else "other rule" if want == "flag" and not (both if real else both & set(r["broken_rules"]))
               else "unnatural" if sum(a["natural"] for a in A) <= 2 * len(A) else "minor?" if any("minor" in a.get("note", "").lower() for a in A) else "ok")
        tab[kind][why + (f" {want}" if real and why == "ok" else "")] += 1
        prov[r["id"]].update(verification_status=why, natural=[a["natural"] for a in A], notes=[a.get("note", "") for a in A])
        if why == "ok":
            broken = sorted(both if real else set(r["broken_rules"])) if want == "flag" else []
            r.update(verdict=want, broken_rules=broken, evidence=sorted({r["target"], *(c for a in A for c in a["cite"] if 1 <= c <= r["target"])}) if want != "allow" else [])
            rules = {n: {"key": identify(t)[0], "text": t} for n, t in read_rules(r["policy"]).items()}
            rules.update({n: {"key": n, "text": t} for n, t in re.findall(r"(?m)^(A\d+)\. (.*)$", HEAD)})
            ready.append(penalised({**r, "action": action(want, broken, {"rules": rules})}))
        else:
            waiting.append(r)
    for name, L in (("ready", ready), ("waiting", waiting)): (D / f"{name}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in L), encoding="utf-8")
    (D / "provenance.jsonl").write_text("".join(json.dumps(p, ensure_ascii=False) + "\n" for p in prov.values()), encoding="utf-8")
    for k, c in sorted(tab.items()): print(k, dict(c))
    print("ready", len(ready), Counter(r["verdict"] for r in ready), Counter(r["split"] for r in ready), "waiting", len(waiting))
    nat = defaultdict(list)
    for r in rows: nat[r["variant"].split(":")[1]] += [a["natural"] for a in got[r["id"]]]
    print("natural", {k: round(sum(v) / len(v), 2) for k, v in nat.items() if v})
