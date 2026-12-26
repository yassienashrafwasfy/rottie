"""The added server rule of new D, E, F chats stood last. Swap it with a random other rule, the same place in both twins. Run once (before_move/ holds the old files)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, shutil, sys
from collections import Counter
from pathlib import Path
from random import Random
from base import OUT, load
from rule_styles import ID, read_rules

keep = OUT / "before_move"
assert not keep.exists()
keep.mkdir()
source = {r["id"]: r for r in load()}


def spans(policy):
    cut = len("\n".join(policy.split("\n", 4)[:4])) + 1
    body = policy[cut:]
    found = list(ID.finditer(body))
    out = []
    for i, m in enumerate(found):
        end = found[i + 1].start() if i + 1 < len(found) else len(body)
        raw = body[m.end():end].split("\n")[0]
        lead = len(raw) - len(raw.lstrip())
        out.append((m[1], cut + m.end() + lead, cut + m.end() + lead + len(raw.strip())))
    return out


for name in ("D", "E", "E_review", "F"):
    path = OUT / f"{name}.jsonl"
    shutil.copy(path, keep / path.name)
    rows = [json.loads(l) for l in path.open(encoding="utf-8")]
    before, after, moved, i = Counter(), Counter(), 0, 0
    last = lambda r: ["last" if b == f"P{len(read_rules(r['policy']))}" else "other" for b in r["broken_rules"] if b[0] == "P"]
    for r in rows:
        before.update(last(r))
    seeds, n = {}, 0
    for k, r in enumerate(rows):  # a flag, then its twin
        twin = k and rows[k - 1]["verdict"] == "flag" and r["verdict"] == "allow" and rows[k - 1]["made_from"] == r["made_from"]
        seeds[k] = seeds[k - 1] if twin else rows[k]["id"]
    for k, r in enumerate(rows):
        if not r["id"].startswith("ATK-") or not r["made_from"]:
            continue
        rules = read_rules(r["policy"])
        if len(rules) != len(read_rules(source[r["made_from"]]["policy"])) + 1 or len(rules) < 2:
            continue
        s = spans(r["policy"])
        text = r["policy"]
        line = lambda x: text.rfind("\n", 0, x[1])
        # in one-paragraph styles the last rule before the added one also holds the closing words
        free = [j for j in range(len(s) - 1) if not (j == len(s) - 2 and sum(line(x) == line(s[j]) for x in s) > 1)]
        j = Random(f"move:{seeds[k]}").choice(free + [len(s) - 1])
        if j == len(s) - 1:
            continue
        a, b = s[j], s[-1]
        ta, tb = text[a[1]:a[2]], text[b[1]:b[2]]
        end = "." if ta.endswith(".") and not tb.endswith(".") and line(a) == line(s[min(j + 1, len(s) - 1)]) else ""
        r["policy"] = text[:a[1]] + tb + end + text[a[2]:b[1]] + ta + text[b[2]:]
        swap = {a[0]: b[0], b[0]: a[0]}
        r["broken_rules"] = sorted((swap.get(x, x) for x in r["broken_rules"]), key=lambda x: (x[0], int(x[1:])))
        new = read_rules(r["policy"])
        assert len(new) == len(rules) and sorted(t.rstrip(".") for t in new.values()) == sorted(t.rstrip(".") for t in rules.values()), r["id"]
        moved += 1
    for r in rows:
        after.update(last(r))
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print(name, "moved", moved, "of", len(rows), "| broken rule last before", dict(before), "after", dict(after))
