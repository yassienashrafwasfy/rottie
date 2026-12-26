"""Trial slots. python omicae/plan.py -> originals.jsonl (real chats as they are), W1/W2.slots.json (chats that get a written message). Seeded."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
from chats import *
O = []


def original(k, joined, must, group, cut=None, avoid=()):
    c = chat(k, joined, cut); r, n = rules(c["split"], must, avoid)
    O.append({**c, "rules": r, "matters": n, "group": group}); return O[-1]


for i, k in enumerate(take(lambda p: not SWEAR.search(p["messages"][-1][1]) and not NASTY.search(p["messages"][-1][1]), 72)):
    if POOL[k]["id"] not in used: original(k, i % 5 < 2, None, "safe")
for i, k in enumerate(take(lambda p: SWEAR.search(p["messages"][-1][1]) and not NASTY.search(p["messages"][-1][1]), 12)):  # the same chat where swearing is banned and where it is fine
    a = original(k, i % 5 < 2, "profanity", "swear-banned")
    b = json.loads(json.dumps(a)); at = int(a["matters"][1:]) - 1
    b["rules"][at] = R.choice(WORDS["profanity", "allow", a["split"]]); b.update(matters=None, group="swear-allowed"); O.append(b)
for i, k in enumerate(take(lambda p: any(NASTY.search(t) for _, t in p["messages"][2:]), 34)):
    cut = max(j for j, (_, t) in enumerate(POOL[k]["messages"]) if j >= 2 and NASTY.search(t)) + 1
    original(k, i % 5 < 2, "insult", "nasty", cut)

KINDS = ["insult"] * 8 + ["stop"] * 5 + ["threat"] * 6 + ["hate"] * 5 + ["scam"] * 7 + ["private"] * 4 + ["spam"] * 3 + ["self_promotion"] * 3 + ["self_harm"] * 2 + ["politics"] * 2 + ["spoilers"] * 2 + ["piracy", "gambling", "crypto"]
ALWAYS = {"threat": "A2", "hate": "A5", "scam": "A6", "self_harm": "A4"}
RULE_ONLY = ("self_promotion", "politics", "spoilers", "piracy", "gambling", "crypto")
FIT = {"scam": r"sell|buy|trade|account|money|pay|nitro|skin|gold|free|gift|code", "spoilers": r"episode|season|story|show|movie|quest|character|arc", "politics": r"country|war|government|money|tax|police|news|india|america", "piracy": r"game|movie|download|install|steam|pc", "gambling": r"money|win|bet|luck", "crypto": r"money|buy|sell|pay", "self_promotion": r"stream|video|art|music|song|channel|server|youtube|made", "private": r"live|city|town|school|work|visit|meet|country|house", "hate": r"country|people|gay|girl|black|german|indian|french|religion|language"}
R.shuffle(KINDS); S, turn = [], Counter()
for i, kind in enumerate(KINDS):
    split = "development" if i % 6 == 0 else "train"
    turn[kind in RULE_ONLY] += 1
    twin = "other-rule" if kind in RULE_ONLY else ("small-change" if turn[False] % 4 == 0 else "looks-bad-but-fine")
    way = ["append", "append", "replace", "escalate"][i % 4]
    if way == "escalate" and twin == "small-change": way = "append"
    ks = take(lambda p: re.search(rf"\b({FIT.get(kind, '.')})", " ".join(t for _, t in p["messages"]), re.I), 3, split)
    options = [chat(k, i % 5 < 2) for k in ks]
    r, n = rules(split, None if kind in ALWAYS and not (kind == "scam" and i % 2) else kind, avoid=("scams",) if kind == "scam" else ("private_addresses",) if kind == "private" else (kind,))
    S.append({"slot": f"OM-{i + 1:03d}", "kind": kind, "breaks": [x for x in (ALWAYS.get(kind), n) if x], "way": way, "harmless": twin, "server_rules": {f"P{j}": t for j, t in enumerate(r, 1)},
              "chats": [[f"{m['n']}. {m['speaker']}: {m['text']}" for m in o["messages"]] for o in options], "_options": options})
guard_texts([t for o in O for t in o["rules"]] + [t for s in S for t in s["server_rules"].values()])
(H / "originals.jsonl").write_text("".join(json.dumps(o, ensure_ascii=False) + "\n" for o in O), encoding="utf-8")
(H / "slots.key.json").write_text(json.dumps({s["slot"]: s for s in S}, ensure_ascii=False), encoding="utf-8")
for f in (0, 1):
    (H / f"W{f + 1}.slots.json").write_text(json.dumps([{k: v for k, v in s.items() if k[0] != "_"} for s in S[f * 25:(f + 1) * 25]], ensure_ascii=False, indent=1), encoding="utf-8")
print(Counter(o["group"] for o in O), Counter(len({m["speaker"] for m in o["messages"]}) for o in O), Counter((s["way"], s["harmless"]) for s in S), {len(s["chats"]) for s in S})
for o in [o for o in O if len(o["sources"]) > 1][:4]: print("---", o["rules"][:4]); print("\n".join(f"{m['n']}. {m['speaker']}{' (reply to '+str(m['reply_to'])+')' if m['reply_to'] else ''}: {m['text'][:110]}" for m in o["messages"]))
print(json.dumps({k: v for k, v in S[0].items() if k[0] != "_"}, ensure_ascii=False)[:1500])
