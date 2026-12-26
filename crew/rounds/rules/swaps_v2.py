"""Rule swaps fixed at the cause. A Haiku writer names what the last message breaks (allow to flag) and screens flag chats
(flag to allow); code builds the versions; rule_swaps.write_review and rule_swaps.score handle the blind judge.

python swaps_v2.py ask DIR N_UP     write DIR/up-NN.txt, DIR/down-NN.txt for the writer, and DIR/ask.json
python swaps_v2.py test DIR OUT     30 versions per direction from the writer's answers
python swaps_v2.py full DIR OUT TESTDIR   all the rest, per direction (--only up|down)
python swaps_v2.py fewer OUT N SKIPDIR...   N versions with 1 to 3 rules on unused chats
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys
from collections import Counter
from pathlib import Path
from random import Random
from check_crew import norm
import rule_swaps as s
from rule_styles import split_policy

LIST = ("explicit_talk", "sexual_jokes", "flirting", "dating_requests", "affection", "sex_education", "roleplay", "adult_promotion", "profanity",
        "unrelated_politics", "unrelated_spoilers", "unrelated_substances", "unrelated_religion", "unrelated_gambling", "unrelated_crypto",
        "unrelated_english_only", "unrelated_self_promotion", "unrelated_spam", "unrelated_piracy")
OBJECTION = re.compile(r"\b(stop|stfu|not interested|leave \w+ alone|said no|i said|don'?t want|uncomfortable|creepy|gross|ew+|knock it off|mods?|reported|no thanks|nah)\b", re.I)
MORE_MILDER = {"adult_promotion": ()}


def show(c, rules=None):
    lines = [f"{m['n']}. {m['speaker']}" + (f" (reply to {m['reply_to']})" if m["reply_to"] else "") + f": {m['text']}" for m in c["messages"]]
    return f"### {c['id']}\n" + (f"Rules: {rules}\n" if rules else "") + "\n".join(lines)


def down_candidates(rows):
    for r in rows:
        b = r["broken_rules"]
        if r["verdict"] != "flag" or len(b) != 1 or b[0].startswith("A"):
            continue
        rules = s.rules_of(r)
        if rules[int(b[0][1:]) - 1][1] in s.PERMITTABLE and not any(OBJECTION.search(m["text"]) for m in r["messages"]):
            yield r


def ask(folder, n_up, size=50):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    rng = Random("swaps-v2")
    used = {json.loads(l)["made_from"] for l in (Path("swap_run/RSTEST/cases.jsonl")).open(encoding="utf-8")}
    rows = [r for r in s.sources() if r["id"] not in used]
    rng.shuffle(rows)
    up = [r for r in rows if r["verdict"] == "allow"][:n_up]
    down = list(down_candidates(rows))
    lists = {}
    for i in range(0, len(up), size):
        name = f"up-{i // size + 1:02d}"
        wordings = {f"R{n}": s.wording(k, "forbid", rng)[:2] for n, k in enumerate(LIST, 1)}
        lists[name] = wordings
        head = "Rules:\n" + "\n".join(f"{n}: {t}" for n, (t, _) in wordings.items())
        (folder / f"{name}.txt").write_text(head + "\n\n" + "\n\n".join(show(r) for r in up[i:i + size]) + "\n", encoding="utf-8")
    for i in range(0, len(down), size):
        blocks = [show(r, split_policy(r["policy"])[1].replace("\n", " ") + f"\nBroken: {r['broken_rules'][0]}") for r in down[i:i + size]]
        (folder / f"down-{i // size + 1:02d}.txt").write_text("\n\n".join(blocks) + "\n", encoding="utf-8")
    (folder / "ask.json").write_text(json.dumps({"lists": lists, "up": {r["id"]: f"up-{i // size + 1:02d}" for i, r in enumerate(up)}, "down": [r["id"] for r in down]}))
    print("up", len(up), "down", len(down))


def answers(folder, prefix):
    found, bad = {}, 0
    for f in sorted(Path(folder).glob(f"{prefix}-*.jsonl")):
        for line in filter(str.strip, f.open(encoding="utf-8")):
            try:
                a = json.loads(line)
                found[a["id"]] = a
            except (ValueError, KeyError):
                bad += 1
    return found, bad


def up_cases(folder, rows):
    meta = json.loads((Path(folder) / "ask.json").read_text())
    found, bad = answers(folder, "up")
    out, why = [], Counter(bad_line=bad)
    for i, a in found.items():
        if i not in meta["up"]:
            why["unknown id"] += 1
            continue
        if a.get("rule") in (None, "none"):
            why["none"] += 1
            continue
        r = rows[i]
        named = meta["lists"][meta["up"][i]].get(a["rule"])
        quote = norm(str(a.get("quote", ""))).strip()
        if not named or not quote or quote not in norm(r["messages"][-1]["text"]):
            why["quote not in last message"] += 1
            continue
        text, key = named
        rng = Random(f"up:{i}")
        rules = s.rules_of(r)
        if any(x[1] == key and x[2] == "forbid" for x in rules):
            why["server already forbids it"] += 1
            continue
        stronger = {k for k, milder in s.MILDER.items() if key in milder}
        new = [x for x in rules if x[1] != key and not (x[1] in stronger and x[2] == "allow")]
        new.insert(rng.randint(0, len(new)), (text, key, "forbid"))
        c = s.case(r, new, "flag", s.numbers(new, {key}), "swap:allow-flag")
        c["evidence"] = [r["target"]]
        out.append(c)
    print("allow->flag: answered", len(found), "of", len(meta["up"]), "named", len(out), dict(why))
    return out


def down_cases(folder, rows):
    meta = json.loads((Path(folder) / "ask.json").read_text())
    found, bad = answers(folder, "down")
    out, why = [], Counter(bad_line=bad)
    for i, a in found.items():
        if i not in meta["down"]:
            why["unknown id"] += 1
            continue
        if a.get("objected") is not False:
            why["objected or ignored"] += 1
            continue
        r = rows[i]
        rng = Random(f"down:{i}")
        rules = s.rules_of(r)
        broken = int(r["broken_rules"][0][1:]) - 1
        named = {int(p[1:]) - 1 for p in a.get("also", []) if re.fullmatch(r"P\d+", str(p)) and 0 < int(p[1:]) <= len(rules)} - {broken}
        key = rules[broken][1]
        permit, drop, ok = {broken}, set(), True
        for n, x in enumerate(rules):
            if n == broken:
                continue
            if x[1] in ("harassment", "vague") or x[1] in s.MILDER.get(key, ()) and x[2] == "forbid":
                drop.add(n)
            elif x[1] == key and x[2] == "forbid":
                drop.add(n)
            elif n in named:
                if x[1] in s.PERMITTABLE and x[2] == "forbid":
                    permit.add(n)
                elif x[1] and x[1].startswith("unrelated_"):
                    drop.add(n)
                else:
                    ok = False  # an unknown rule or a consent limit: cannot be permitted
        if not ok:
            why["another ban cannot be permitted"] += 1
            continue
        new = [s.wording(x[1], "allow", rng) if n in permit else x for n, x in enumerate(rules) if n not in drop]
        out.append(s.case(r, new, "allow", [], "swap:flag-allow"))
    print("flag->allow: screened", len(found), "of", len(meta["down"]), "usable", len(out), dict(why))
    return out


def finish(out, cases):
    Random(f"mix:{out}").shuffle(cases)
    s.guard_texts(m["text"] for c in cases for m in c["messages"])
    s.write_review(Path(out), cases)
    print(out, len(cases), dict(Counter(c["variant"] for c in cases)))


if __name__ == "__main__":
    mode, *args = sys.argv[1:]
    rows = {r["id"]: r for r in s.sources()}
    if mode == "ask":
        ask(args[0], int(args[1]))
    elif mode in ("test", "full"):
        only = args[args.index("--only") + 1] if "--only" in args else None
        up = up_cases(args[0], rows) if only != "down" else []
        down = down_cases(args[0], rows) if only != "up" else []
        for group in (up, down):
            group.sort(key=lambda c: c["id"])
            Random("pick").shuffle(group)
        if mode == "test":
            finish(args[1], up[:30] + down[:30])
        else:
            used = {json.loads(l)["made_from"] for l in (Path(args[2]) / "cases.jsonl").open(encoding="utf-8")}
            finish(args[1], [c for c in up + down if c["made_from"] not in used])
    elif mode == "fewer":
        used = {json.loads(l)["made_from"] for d in args[2:] for l in (Path(d) / "cases.jsonl").open(encoding="utf-8")}
        pool = [r for r in rows.values() if r["id"] not in used]
        Random("fewer-full").shuffle(pool)
        by = {}
        for r in pool:
            if c := s.fewer(r, Random(f"b:{r['id']}")):
                by.setdefault(c["variant"], []).append(c)
        cut = []
        while len(cut) < int(args[1]) and any(by.values()):
            cut += [by[k].pop() for k in sorted(by) if by[k]]
        finish(args[0], cut[:int(args[1])])
