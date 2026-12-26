"""Copies of existing text chats whose server rules are written in new words (same meaning, same answer; code only).
Run from crew/: python rule_variety/make.py   Uses only wordings the blind check called "same"."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))  # crew/
import paths  # noqa: E402, F401
import copy, json, re, sys
from collections import Counter, defaultdict
from pathlib import Path
from random import Random
H = paths.WORK / "rule_variety"
C = H.parent
from locked_test_guard import guard_texts
from row_v2 import penalised
from rule_styles import STYLES, read_rules, split_policy
from rule_swaps import identify
from widen_a2.apply import apply

R = Random(12241)
N = {"train": 750, "development": 150}
label = {a["id"]: a["label"] for f in H.glob("check[12].jsonl") for a in map(json.loads, f.open(encoding="utf-8"))}
WORDS, use = defaultdict(list), Counter()
for i, a in json.loads((H / "check.key.json").read_text(encoding="utf-8")).items():
    if label[i] == "same":
        WORDS[a["key"], a["stance"], a["split"]].append(a["text"])
rows = [apply(json.loads(l)) for s in N for l in (C.parent.parent / "source_20261223" / f"{s}.jsonl").open(encoding="utf-8")]
rows = [r for r in rows if not r["images"] and not r["variant"] and not r["made_from"] and r["verdict"] != "review"]
R.shuffle(rows)


def swappable(r):
    """rule number -> (key, stance) for every rule that has new wordings in this split"""
    out = {n: identify(t) for n, t in read_rules(r["policy"]).items()}
    return {n: k for n, k in out.items() if k[0] and WORDS.get((*k, r["split"]))}


def ready(r):
    s = swappable(r)
    server = [b for b in r["broken_rules"] if b[0] == "P"]
    return s if len(s) >= 2 and all(b in s for b in server) else None


def write(r, s):
    rules = read_rules(r["policy"])
    for n, k in s.items():
        text = min(WORDS[(*k, r["split"])], key=lambda t: (use[t], R.random()))
        use[text] += 1; rules[n] = text
    style = R.choice([x for x in STYLES if x != "capitals"])
    policy = split_policy(r["policy"])[0] + "\n" + STYLES[style](list(rules.items()), R)
    assert read_rules(policy).keys() == rules.keys(), r["id"]
    guard_texts(rules.values())
    # new words can add or drop a penalty ("... gets deleted"), so the action is worked out again
    return penalised({**copy.deepcopy(r), "id": f"RUL-{len(OUT) + 1:04d}", "policy": policy, "variant": f"rules:reworded:{style}", "made_from": r["id"]})


OUT, scenes, group = [], set(), Counter()
left = {(s, v): round(n * p) for s, n in N.items() for v, p in (("flag", .5), ("allow", .5))}
for cap in (2, 6, 15, 40, 999):  # spread over the broken rule, or the permission that matters for an allow
    for r in rows:
        if r["scene_id"] in scenes or not left[r["split"], r["verdict"]]:
            continue
        s = ready(r)
        if not s:
            continue
        about = tuple(sorted(s[b] for b in r["broken_rules"] if b in s)) or (r["broken_rules"] and "always-on") or next((k for k in s.values() if k[1] == "allow"), r["kind"])
        if group[r["split"], r["verdict"], about] >= cap:
            continue
        group[r["split"], r["verdict"], about] += 1
        scenes.add(r["scene_id"]); left[r["split"], r["verdict"]] -= 1
        OUT.append(write(r, s))
(H / "rows.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in OUT), encoding="utf-8")
print(len(OUT), Counter((r["split"], r["verdict"]) for r in OUT), "still wanted", +Counter(left))
print("wordings used", len(use), "of", sum(map(len, WORDS.values())), "uses each", min(use.values()), "to", max(use.values()), "rules reworded", sum(use.values()))
print("broken", Counter(str(k[2]) for k in group.elements() if k[1] == "flag").most_common(40))
for r in R.sample(OUT, 6):
    print("---", r["id"], r["made_from"], r["variant"], r["verdict"], r["broken_rules"], r["policy"].split("\n", 7)[-1][:900], "|| LAST:", r["messages"][-1]["text"][:140])
