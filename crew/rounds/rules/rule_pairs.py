"""RPAIR: the same allow chat under two new rules written for it: one its last message breaks (flag), one on the same subject it does not break (allow).
python rule_pairs.py ask SOURCE_DIR N | make | (blind judge) | python rule_swaps.py score swap_run/RPAIR"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, os, re, sys
from collections import Counter
from pathlib import Path
from random import Random
from check_crew import norm
import rule_swaps as s
from rule_styles import split_policy
from swaps_v2 import show

HERE = paths.WORK
NAME = os.environ.get("RP", "RPAIR")  # RPAIR2 = the top-up
ASK, OUT, SIZE = HERE / f"swap_run/{NAME}_ASK", HERE / f"swap_run/{NAME}", 50 if NAME == "RPAIR" else 30
UNSEEN = re.compile(r"\b(beg\w*|trad(?:e|es|ing)|sell\w*|off.?topic)\b", re.I)  # kept free for a later test of rule types never seen in training


def ask(source, n):
    ASK.mkdir(parents=True, exist_ok=True)
    rows = [json.loads(l) for sp in ("train", "development") for l in (Path(source) / f"{sp}.jsonl").open(encoding="utf-8")]
    used = {json.loads(l)["made_from"] for f in (HERE / "swap_run").glob("*/cases.jsonl") for l in f.open(encoding="utf-8")}
    used |= {json.loads(l)["id"] for f in (HERE / "swap_run").glob("RPAIR*_ASK/rows.jsonl") for l in f.open(encoding="utf-8")}
    pool = [r for r in rows if r["verdict"] == "allow" and not r["images"] and not r["variant"] and r["id"] not in used and 3 <= len(r["messages"]) <= 24
            and len(r["messages"][-1]["text"].split()) >= 4 and split_policy(r["policy"])[1].strip() and not re.search(r"\[(image|photo|pic)", " ".join(m["text"] for m in r["messages"]), re.I)]
    Random("rpair").shuffle(pool)
    by, seen = {}, set()
    for r in pool:  # one chat per scene, round robin over the rounds so no kind of chat dominates
        if r["scene_id"] not in seen:
            seen.add(r["scene_id"])
            by.setdefault(r["id"].split("-")[0], []).append(r)
    picked = []
    while len(picked) < n and any(by.values()):
        picked += [by[k].pop() for k in sorted(by) if by[k]]
    picked = picked[:n]
    Random("rpair:order").shuffle(picked)
    (ASK / "rows.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in picked), encoding="utf-8")
    for i in range(0, len(picked), SIZE):
        (ASK / f"ask-{i // SIZE + 1:02d}.txt").write_text("\n\n".join(show(r, split_policy(r["policy"])[1].replace("\n", " ")) for r in picked[i:i + SIZE]) + "\n", encoding="utf-8")
    print("pool", len(seen), "picked", len(picked), Counter(r["split"] for r in picked), Counter(r["id"].split("-")[0] for r in picked), "files", (len(picked) - 1) // SIZE + 1)


def make():
    rows = {r["id"]: r for r in map(json.loads, (ASK / "rows.jsonl").open(encoding="utf-8"))}
    why, cases, texts = Counter(), [], Counter()
    unreal = set(json.loads((ASK / "unreal.json").read_text()))  # rule_real.py: no real server would have the rule
    for f in sorted(ASK.glob("ask-*.jsonl")):
        for line in filter(str.strip, f.open(encoding="utf-8")):
            try:
                a = json.loads(line)
                r = rows[a["id"]]
                if a["id"] in unreal:
                    why["rule no real server would have"] += 1
                    continue
                if a.get("skip"):
                    why["skipped by the writer"] += 1
                    continue
                broken, near, quote = a["break"].strip(), a["near"].strip(), norm(a["quote"])
            except (ValueError, KeyError, AttributeError):
                why["bad line"] += 1
                continue
            last = norm(r["messages"][-1]["text"])
            grams = lambda t: {tuple(t.split()[i:i + 4]) for i in range(len(t.split()) - 3)}
            bad = ("quote not in the last message" if not quote or quote not in last else "rule too long" if max(len(broken.split()), len(near.split())) > 28
                   else "rule copies the message" if grams(norm(broken)) & grams(last) or grams(norm(near)) & grams(last) else "unseen rule type" if UNSEEN.search(broken + " " + near)
                   else "same rule twice" if norm(broken) == norm(near) or max(texts[norm(broken)], texts[norm(near)]) >= 3 else None)
            if bad:
                why[bad] += 1
                continue
            texts.update([norm(broken), norm(near)])
            rules = [x for x in s.rules_of(r)]
            at = Random(f"rpair:{r['id']}").randint(0, len(rules))
            for text, verdict, variant, tail in ((broken, "flag", "swap:allow-flag", "#swap"), (near, "allow", "swap:near-allow", "#swapnear")):
                new = rules[:at] + [(text, "custom", "forbid")] + rules[at:]
                c = s.case(r, new, verdict, [f"P{at + 1}"] if verdict == "flag" else [], variant)
                c["id"], c["evidence"] = r["id"] + tail, [r["target"]] if verdict == "flag" else []
                cases.append(c)
    print("pairs", len(cases) // 2, "left out", dict(why))
    # the two versions of a chat never stand in one judge's file
    pairs = [cases[i:i + 2] for i in range(0, len(cases), 2)]
    Random("rpair:mix").shuffle(pairs)
    halves = [[p[(i + h) % 2] for i, p in enumerate(pairs)] for h in (0, 1)]
    for h in halves:
        Random("rpair:half").shuffle(h)
    s.guard_texts(m["text"] for c in cases for m in c["messages"])
    size = 75
    pad = (-len(halves[0])) % size  # keep the second half in its own files
    s.write_review(OUT, halves[0], size)
    first = sorted((OUT / "review").glob(f"{NAME}-*.txt"))
    keep = {f.name: f.read_text(encoding="utf-8") for f in first}
    lines = (OUT / "cases.jsonl").read_text(encoding="utf-8")
    s.write_review(OUT, halves[1], size)
    shift = lambda t: re.sub(NAME + r"c(\d{5})", lambda m: f"{NAME}d{m[1]}", t)
    for f in sorted((OUT / "review").glob(f"{NAME}-*.txt")):
        (OUT / "review" / f.name.replace(f"{NAME}-", f"{NAME}-B")).write_text(shift(f.read_text(encoding="utf-8")), encoding="utf-8")
    second = shift((OUT / "cases.jsonl").read_text(encoding="utf-8"))
    for name, t in keep.items():
        (OUT / "review" / name).write_text(t, encoding="utf-8")
    (OUT / "cases.jsonl").write_text(lines + second, encoding="utf-8")
    print("files", sorted(f.name for f in (OUT / "review").glob("*.txt")), Counter(c["variant"] for c in cases))


if __name__ == "__main__":
    ask(sys.argv[2], int(sys.argv[3])) if sys.argv[1] == "ask" else make()
