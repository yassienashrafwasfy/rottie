"""Gap round: rules that appear in many policies but are almost never broken. python omicae/plan3.py -> r3/slots, r3/W01..; no originals."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, re
from collections import Counter
from chats import *
D = H / "r3"; D.mkdir(exist_ok=True)
R.seed(20263)
for f in (H / "provenance.jsonl", H / "r2" / "provenance.jsonl"):
    used.update(x for p in map(json.loads, f.open(encoding="utf-8")) for x in p["source_conversation_id"])
GAPS = ["bot_commands", "politics", "memes", "threads", "spoilers", "pizza", "piracy", "english_only", "impersonation", "crypto", "gambling", "religion", "moderator_requests", "roles", "raids", "private_addresses", "owner_ping", "spam", "scams", "substances", "self_promotion"]
PER = 36
FIT = {"politics": r"country|war|government|tax|police|news|vote|india|america", "spoilers": r"episode|season|story|show|movie|quest|character|arc|anime", "piracy": r"game|movie|download|install|steam|pc", "gambling": r"money|win|bet|luck|skins", "crypto": r"money|buy|sell|pay|coin",
       "self_promotion": r"stream|video|art|music|song|channel|youtube|made", "scams": r"sell|buy|trade|account|money|pay|nitro|skin|gold|free|gift|code", "religion": r"god|religion|church|pray|belief|culture", "pizza": r"pizza|food|eat|lunch|dinner|hungry", "substances": r"drink|beer|party|bored|tired|weekend|night"}
LONG = ("scams", "private_addresses", "self_promotion", "spoilers", "crypto", "piracy", "gambling", "impersonation", "politics", "religion", "raids", "english_only")
sizes = [min(20, max(3, len(t.split()))) for p in POOL for _, t in p["messages"] if len(t.split()) >= 3]
kinds = [k for k in GAPS for _ in range(PER)]; R.shuffle(kinds)
S = []
for i, kind in enumerate(kinds):
    split = "development" if i % 6 == 0 else "train"
    twin = ["looks-bad-but-fine", "looks-bad-but-fine", "small-change", "other-rule", "other-rule"][i % 5]
    way = "escalate" if kind in ("spam", "threads") else ["append", "append", "replace", "escalate"][i % 4]
    if way == "escalate" and twin == "small-change": way = "append"
    ks = take(lambda p: re.search(rf"\b({FIT.get(kind, '.')})", " ".join(t for _, t in p["messages"]), re.I), 2, split) or take(lambda p: True, 2, split)
    options = [chat(k, i % 5 < 2) for k in ks]
    r, n = rules(split, kind, avoid=(kind,))
    size = max(R.choice(sizes), 7 if kind in LONG else 3)
    S.append({"slot": f"OG-{i + 1:03d}", "kind": kind, "breaks": [x for x in (n, "A6" if kind == "scams" else None) if x], "way": way, "harmless": twin, "max_words": size + 2, "capital": R.random() < .52, "comma": R.random() < .15,
              "server_rules": {f"P{j}": t for j, t in enumerate(r, 1)}, "chats": [[f"{m['n']}. {m['speaker']}: {m['text']}" for m in o["messages"]] for o in options], "_options": options})
guard_texts([t for s in S for t in s["server_rules"].values()])
(D / "originals.jsonl").write_text("", encoding="utf-8")
(D / "slots.key.json").write_text(json.dumps({s["slot"]: s for s in S}, ensure_ascii=False), encoding="utf-8")
for f in range(0, len(S), 30):
    (D / f"W{f // 30 + 1:02d}.slots.json").write_text(json.dumps([{k: v for k, v in s.items() if k[0] != "_"} for s in S[f:f + 30]], ensure_ascii=False, indent=1), encoding="utf-8")
print(len(S), Counter(s["kind"] for s in S).most_common(3), Counter(s["harmless"] for s in S), Counter(s["way"] for s in S), len(S) // 30)
