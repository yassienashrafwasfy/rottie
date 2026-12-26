"""Slots for new rule wordings (A) and logic rules on existing chats (B). python rule_variety/plan.py   (seeded, changes no data)"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys
from collections import Counter
from pathlib import Path
from random import Random
H = paths.WORK / "rule_variety"
C = H.parent
from rule_styles import read_rules
from rule_swaps import R as LIBRARY, UNRELATED, identify
rng = Random(1224)
A = [{"key": k, "stance": s, "existing": rng.sample(list(L), min(4, len(L)))} for k, S in LIBRARY.items() for s, L in S.items()]
A += [{"key": k, "stance": "forbid", "existing": list(L)[:4]} for k, L in UNRELATED.items()]
rng.shuffle(A)
half = (len(A) + 1) // 2
for i in (0, 1):
    (H / f"A{i + 1}.slots.json").write_text(json.dumps(A[i * half:(i + 1) * half], ensure_ascii=False, indent=1), encoding="utf-8")
LOGIC = {"exception": "a ban or permission with an exception (except, unless, but not)", "place": "depends on the channel the chat is in (the channel name is given)",
         "limit": "a number, a count or how often (at most two links, one ping, three messages in a row)", "definition": "says what a word means on this server, wider or narrower than people expect (what counts as X here)",
         "permission": "needs a yes from somebody named or a role, asked and answered in the chat", "two-rules": "two rules that work together: the second narrows, overrides or points to the first (P3 does not apply to ...)",
         "who": "depends on who it is about or aimed at (members, outsiders, public people, yourself, the one who asked)", "positive": "only says what TO do, never what is forbidden (keep X in Y, always tag Z)"}
VOICES = ["very short, lower case", "formal, like a contract", "friendly and chatty", "question and answer (Can I ...? Only ...)", "strict, tired moderator", "written by somebody whose first language is not English, clear but a bit off",
          "gives the reason behind the rule", "one long sentence with two conditions", "plain and neutral", "gamer or club slang"]
rows = [json.loads(l) for s in ("train", "development") for l in (C.parent.parent / "source_20261223" / f"{s}.jsonl").open(encoding="utf-8")]
ok = []
for r in rows:
    if r["images"] or r["variant"] or r["made_from"] or r["verdict"] == "review" or not 3 <= len(r["messages"]) <= 22 or any(b[0] == "A" for b in r["broken_rules"]):
        continue
    ru = read_rules(r["policy"])
    if any(re.search(r"threat|scam|phish|hate|consent", ru[b], re.I) for b in r["broken_rules"]) or r["kind"] in ("consent", "minor"):
        continue
    ok.append((r, ru))
rng.shuffle(ok)
used, S = set(), []
quota = Counter({"train": 250, "development": 50})
kinds = Counter()
for cap in (12, 30, 80, 999):
    for r, ru in ok:
        if quota[r["split"]] and r["scene_id"] not in used and kinds[r["kind"], r["verdict"]] < cap:
            used.add(r["scene_id"]); quota[r["split"]] -= 1; kinds[r["kind"], r["verdict"]] += 1
            S.append((r, ru))
rng.shuffle(S)
names, slots = list(LOGIC), []
for i, (r, ru) in enumerate(S):
    slots.append({"slot": f"RL-{i + 1:03d}", "logic": names[i % len(names)], "voice": rng.choice(VOICES), "platform": r["platform"], "channel": r["channel"], "messages": [f"{m['n']}. {m['speaker']}: {m['text']}" for m in r["messages"]]})
(H / "key.json").write_text(json.dumps({s["slot"]: r["id"] for s, (r, _) in zip(slots, S)}))
for i in range(5):
    (H / f"B{i + 1}.slots.json").write_text(json.dumps({"logic": LOGIC, "slots": slots[i * 60:(i + 1) * 60]}, ensure_ascii=False, indent=1), encoding="utf-8")
print(len(A), "rule meanings", len(slots), "chats", kinds.most_common(30), Counter(s["logic"] for s in slots), Counter(s["channel"] for s in slots).most_common(12))
