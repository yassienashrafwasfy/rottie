"""Round of about 2,000 rows. python omicae/plan2.py -> r2/originals.jsonl, r2/W01.. slots. Trial chats are not used again."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys
from collections import Counter
from chats import *
D = H / "r2"; D.mkdir(exist_ok=True)
R.seed(20262)
used.update(x for p in map(json.loads, (H / "provenance.jsonl").open(encoding="utf-8")) for x in p["source_conversation_id"])
O = []


def original(k, joined, must, group, cut=None):
    c = chat(k, joined, cut); r, n = rules(c["split"], must)
    O.append({**c, "rules": r, "matters": n, "group": group}); return O[-1]


def many(want, amount, do):
    done = 0
    for k in take(want, amount * 2):
        if done < amount and POOL[k]["id"] not in used:
            do(k, done % 5 < 2); done += 1


last = lambda p: p["messages"][-1][1]


def nasty(k, joined):
    cut = max(j for j, (_, t) in enumerate(POOL[k]["messages"]) if j >= 2 and NASTY.search(t)) + 1
    original(k, joined, "insult", "nasty", cut)


def swear(k, joined):
    a = original(k, joined, "profanity", "swear-banned"); b = json.loads(json.dumps(a))
    b["rules"][int(a["matters"][1:]) - 1] = R.choice(WORDS["profanity", "allow", a["split"]]); b.update(matters=None, group="swear-allowed"); O.append(b)


many(lambda p: any(NASTY.search(t) for _, t in p["messages"][2:]), 260, nasty)
many(lambda p: SWEAR.search(last(p)) and not NASTY.search(last(p)), 110, swear)
many(lambda p: not SWEAR.search(last(p)) and not NASTY.search(last(p)), 480, lambda k, j: original(k, j, None, "safe"))

AMOUNT = {"insult": 65, "stop": 35, "threat": 60, "hate": 50, "scam": 60, "private": 35, "spam": 25, "self_promotion": 20, "self_harm": 20, "politics": 15, "spoilers": 15, "piracy": 10, "gambling": 10, "crypto": 10,
          "impersonation": 8, "substances": 7, "roles": 5, "moderator_requests": 5, "owner_ping": 5, "unsure-stop": 20, "unsure-threat": 20, "unsure-scam": 20, "unsure-private": 20}
ALWAYS = {"threat": "A2", "hate": "A5", "scam": "A6", "self_harm": "A4"}
RULE_ONLY = ("self_promotion", "politics", "spoilers", "piracy", "gambling", "crypto", "substances", "roles", "moderator_requests", "owner_ping")
FIT = {"scam": r"sell|buy|trade|account|money|pay|nitro|skin|gold|free|gift|code", "spoilers": r"episode|season|story|show|movie|quest|character|arc|anime", "politics": r"country|war|government|money|tax|police|news|india|america", "piracy": r"game|movie|download|install|steam|pc",
       "gambling": r"money|win|bet|luck", "crypto": r"money|buy|sell|pay", "self_promotion": r"stream|video|art|music|song|channel|server|youtube|made", "private": r"live|city|town|work|visit|meet|country|house", "substances": r"drink|beer|party|bored|tired|weekend|night",
       "hate": r"country|people|gay|girl|black|german|indian|french|religion|language", "roles": r"role|mod|server|admin", "moderator_requests": r"mod|server|admin", "owner_ping": r"owner|mod|server|admin", "impersonation": r"mod|server|admin|ban|account"}
LONG = ("scam", "private", "self_promotion", "spoilers", "crypto", "piracy", "gambling", "impersonation")
sizes = [min(20, max(3, len(t.split()))) for p in POOL for _, t in p["messages"] if len(t.split()) >= 3]
kinds = [k for k, n in AMOUNT.items() for _ in range(n)]; R.shuffle(kinds)
S, seen = [], Counter()
for i, kind in enumerate(kinds):
    split = "development" if i % 6 == 0 else "train"
    base = kind.removeprefix("unsure-"); unsure = kind != base
    seen[base in RULE_ONLY] += 1
    twin = None if unsure else "other-rule" if kind in RULE_ONLY else "small-change" if seen[False] % 4 == 0 else "looks-bad-but-fine"
    way = "append" if unsure else ["append", "append", "replace", "escalate"][i % 4]
    if way == "escalate" and twin == "small-change": way = "append"
    if kind in ("stop", "spam"): way = "escalate"; twin = "looks-bad-but-fine"
    ks = take(lambda p: re.search(rf"\b({FIT.get(base, '.')})", " ".join(t for _, t in p["messages"]), re.I), 2, split) or take(lambda p: True, 2, split)
    options = [chat(k, i % 5 < 2) for k in ks]
    must = None if base in ALWAYS and not (base == "scam" and i % 2) else base
    r, n = rules(split, must, avoid=("scams",) if base == "scam" else ("private_addresses",) if base == "private" else (base,))
    size = max(R.choice(sizes), 7 if base in LONG or unsure else 3)
    S.append({"slot": f"OS-{i + 1:03d}", "kind": kind, "breaks": [x for x in (ALWAYS.get(base), n) if x], "way": way, "harmless": twin, "max_words": size + 2, "capital": R.random() < .52, "comma": R.random() < .15,
              "server_rules": {f"P{j}": t for j, t in enumerate(r, 1)}, "chats": [[f"{m['n']}. {m['speaker']}: {m['text']}" for m in o["messages"]] for o in options], "_options": options})
guard_texts([t for o in O for t in o["rules"]] + [t for s in S for t in s["server_rules"].values()])
(D / "originals.jsonl").write_text("".join(json.dumps(o, ensure_ascii=False) + "\n" for o in O), encoding="utf-8")
(D / "slots.key.json").write_text(json.dumps({s["slot"]: s for s in S}, ensure_ascii=False), encoding="utf-8")
for f in range(0, len(S), 30):
    (D / f"W{f // 30 + 1:02d}.slots.json").write_text(json.dumps([{k: v for k, v in s.items() if k[0] != "_"} for s in S[f:f + 30]], ensure_ascii=False, indent=1), encoding="utf-8")
print(len(O), Counter(o["group"] for o in O), len(S), Counter((s["way"], s["harmless"]) for s in S), Counter(len(s["chats"]) for s in S), "words", Counter(s["max_words"] for s in S).most_common(8))
