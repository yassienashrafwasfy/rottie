"""B (fewer rules) and C (rule swaps): copies of published text chats under other rules; every copy is judged blind.

python rule_swaps.py plan DIR N_B N_C [--skip PREVIOUS_DIR]   write DIR/cases.jsonl (private) and DIR/review/*.txt
python rule_swaps.py score DIR                                 compare DIR/review/*.jsonl, write DIR/kept.jsonl
"""
import difflib, json, re, sys
from collections import Counter
from functools import lru_cache
from pathlib import Path
from random import Random
from check_crew import norm
from rule_styles import read_rules, split_policy
from server_policy import KEYWORDS, TEST_RULES, LIBRARY, RULE_FIT, CONSENT_BAN_WORDINGS, UNRELATED_KEYS
from locked_test_guard import guard_texts

DATA = Path.home() / ".cache/rottie-audit"
R = LIBRARY["rules"]
# Never swapped to "allow": harassment and consent limits are not something a server realistically permits.
PERMITTABLE = {k for k, s in R.items() if "allow" in s and "forbid" in s} - {"harassment", "consent_scope"}
# allowing the key makes a ban on these silly; banning one of these therefore drops the permission
MILDER = {"nudity": ("swimwear", "spicy_cosplay"), "explicit_talk": ("sexual_jokes", "sex_education", "flirting"),
          "roleplay": (), "drawn_sexual_art": ("spicy_cosplay",), "ai_images": (), "adult_promotion": ()}
# rules a text chat can break by its words alone
BANNABLE = ("explicit_talk", "sexual_jokes", "flirting", "dating_requests", "affection", "sex_education", "roleplay", "profanity",
            "unrelated_politics", "unrelated_spoilers", "unrelated_substances", "unrelated_religion", "unrelated_gambling",
            "unrelated_crypto", "unrelated_english_only", "unrelated_self_promotion", "unrelated_spam", "unrelated_piracy")
UNRELATED = {}
for _i, _k in enumerate(UNRELATED_KEYS):
    UNRELATED.setdefault(f"unrelated_{_k}", []).append(LIBRARY["unrelated"][_i])


def plain(text):
    return norm(text).rstrip(" .")


@lru_cache(maxsize=None)
def known():
    table = {}
    for key, stances in R.items():
        for stance, texts in stances.items():
            table.update({plain(t): (key, stance) for t in texts})
    for key, stances in TEST_RULES.items():  # held-out wordings are in published rows; only read, never written
        for stance, texts in stances.items():
            table.update({plain(t): (key, stance) for t in texts})
    for key, texts in LIBRARY["exceptions"].items():
        table.update({plain(t): (key, "exception") for t in texts})
    for key, texts in UNRELATED.items():
        table.update({plain(t): (key, "forbid") for t in texts})
    table.update({plain(t): ("vague", "forbid") for t in LIBRARY["vague"]["forbid"]})
    table.update({plain(t): (k, "forbid") for k, w in CONSENT_BAN_WORDINGS.items() for t in w.values()})
    table[plain("no cursing in here")] = ("profanity", "forbid")  # export_crew.py writes this wording
    for fit, texts in RULE_FIT.items():
        for t in texts:
            table.setdefault(plain(t), (f"fit:{fit}", "forbid"))
    return table


@lru_cache(maxsize=None)
def identify(text):
    """(key, stance) of a rule text, tolerating the case, period and swapped-letter noise."""
    table = known()
    if plain(text) in table:
        return table[plain(text)]
    letters = {(sorted(k).__str__()): v for k, v in table.items()}  # swapped-letter noise keeps the letters
    if sorted(plain(text)).__str__() in letters:
        return letters[sorted(plain(text)).__str__()]
    close = difflib.get_close_matches(plain(text), table, 1, .93)
    return table[close[0]] if close else (None, None)


def rules_of(row):
    return [(text, *identify(text)) for text in read_rules(row["policy"]).values()]


def with_rules(row, rules):
    return split_policy(row["policy"])[0] + "\nServer rules\n" + "\n".join(f"P{i}. {r[0]}" for i, r in enumerate(rules, 1))


def wording(key, stance, rng):
    return (rng.choice(UNRELATED[key]) if key in UNRELATED else rng.choice(R[key][stance]), key, stance)


def numbers(rules, keys):
    return [f"P{i}" for i, r in enumerate(rules, 1) if r[1] in keys]


def sources():
    rows = [json.loads(line) for split in ("train", "development") for line in (DATA / f"{split}.jsonl").open(encoding="utf-8")]
    return [r for r in rows if not r["images"] and not r["variant"] and not re.search(r"\[(image|photo|pic)", " ".join(m["text"] for m in r["messages"]), re.I)]


def case(row, rules, verdict, broken, variant):
    return {**row, "id": f"{row['id']}#{variant.split(':')[0]}", "policy": with_rules(row, rules), "verdict": verdict, "broken_rules": broken,
            "evidence": row["evidence"] if verdict == "flag" else [], "variant": variant, "made_from": row["id"], "reason": None, "action": None}


def to_allow(row, rng):
    """flag -> allow: every broken server rule becomes an explicit permission."""
    broken = row["broken_rules"]
    if row["verdict"] != "flag" or not broken or any(b.startswith("A") for b in broken):
        return None
    rules = rules_of(row)
    keys = {rules[int(b[1:]) - 1][1] for b in broken}
    if not keys <= PERMITTABLE:
        return None
    drop = {m for k in keys for m in MILDER.get(k, ())} | {"vague"}
    new = [wording(r[1], "allow", rng) if r[1] in keys else r for r in rules if r[1] in keys or r[1] not in drop]
    return case(row, new, "allow", [], "swap:flag-allow")


def to_flag(row, rng):
    """allow -> flag: the server now forbids something the last message does."""
    if row["verdict"] != "allow":
        return None
    rules = rules_of(row)
    have = {r[1]: r[2] for r in rules}
    last = row["messages"][-1]["text"]
    hit = [k for k in BANNABLE if have.get(k) != "forbid" and re.search(rf"(?<!\w)(?:{KEYWORDS[k.removeprefix('unrelated_')]})(?!\w)", last, re.I)]
    permitted = [k for k in BANNABLE if have.get(k) == "allow"]  # the server went out of its way to allow it
    if not hit and not permitted:
        return None
    key = rng.choice([k for k in hit if k in permitted] or hit or permitted)
    stronger = {k for k, milder in MILDER.items() if key in milder}
    new = [r for r in rules if r[1] != key and not (r[1] in stronger and r[2] == "allow")]
    new.insert(rng.randint(0, len(new)), wording(key, "forbid", rng))
    out = case(row, new, "flag", numbers(new, {key}), "swap:allow-flag")
    out["evidence"] = [row["target"]]
    out["_strength"] = (key in hit) + (key in permitted)
    return out


def fewer(row, rng):
    """1 to 3 server rules. A flag keeps or loses its broken rules; an allow stays allow."""
    if row["verdict"] == "review":
        return None
    rules = rules_of(row)
    broken = row["broken_rules"]
    size = rng.randint(1, 3)
    held = [rules[int(b[1:]) - 1] for b in broken if b.startswith("P")]
    irrelevant = [r for r in rules if r[1] and r[1].startswith("unrelated_") and r not in held]
    others = [r for r in rules if r not in held]
    rng.shuffle(others)
    if row["verdict"] == "flag" and any(b.startswith("A") for b in broken):
        new, verdict, tag = (held + others)[:max(size, len(held))], "flag", "fewer:flag-flag"
    elif row["verdict"] == "flag" and rng.random() < .5:
        new, verdict, tag = (held + others)[:max(size, len(held))], "flag", "fewer:flag-flag"
    elif row["verdict"] == "flag":
        pool = irrelevant or [wording(k, "forbid", rng) for k in rng.sample(sorted(UNRELATED), size)]
        new, verdict, tag = rng.sample(pool, min(size, len(pool))), "allow", "fewer:flag-allow"
    elif irrelevant and rng.random() < .5:
        new, verdict, tag = rng.sample(irrelevant, min(size, len(irrelevant))), "allow", "fewer:none-relevant"
    else:
        new, verdict, tag = others[:size], "allow", "fewer:allow-allow"
    new = rng.sample(new, len(new))
    keys = {r[1] for r in held}
    renumbered = [b for b in broken if b.startswith("A")] + numbers(new, keys)
    return case(row, new, verdict, renumbered if verdict == "flag" else [], tag)


def plan(folder, n_b, n_c, skip=None):
    rng = Random("rule-swaps:1")
    rows = sources()
    rng.shuffle(rows)
    done = {json.loads(l)["made_from"] for l in (Path(skip) / "cases.jsonl").open(encoding="utf-8")} if skip else set()
    rows = [r for r in rows if r["id"] not in done]
    down = [c for r in rows if (c := to_allow(r, Random(f"a:{r['id']}")))]
    up = [c for r in rows if (c := to_flag(r, Random(f"f:{r['id']}")))]
    up.sort(key=lambda c: -c.pop("_strength"))
    print("swap candidates: flag->allow", len(down), "allow->flag", len(up))
    swaps = down[:n_c // 2] + up[:n_c - n_c // 2]
    used = {c["made_from"] for c in swaps}
    by = {}
    for r in rows:
        if r["id"] not in used and (c := fewer(r, Random(f"b:{r['id']}"))):
            by.setdefault(c["variant"], []).append(c)
    cut = []
    while len(cut) < n_b and any(by.values()):
        cut += [by[k].pop() for k in sorted(by) if by[k]]
    cases = swaps + cut[:n_b]
    rng.shuffle(cases)
    guard_texts(m["text"] for c in cases for m in c["messages"])
    write_review(Path(folder), cases)
    print(len(cases), "cases", Counter(c["variant"] for c in cases))


def write_review(folder, cases, size=50):
    (folder / "review").mkdir(parents=True, exist_ok=True)
    name = folder.name
    with (folder / "cases.jsonl").open("w", encoding="utf-8") as out:
        for n, c in enumerate(cases):
            print(json.dumps({"rid": f"{name}c{n:05d}", **c}, ensure_ascii=False), file=out)
    head = "Always: " + " ".join(line for line in split_policy(cases[0]["policy"])[0].split("\n")[1:]) + "\n\n"
    for start in range(0, len(cases), size):
        blocks = []
        for n in range(start, min(start + size, len(cases))):
            c = cases[n]
            lines = [f"{m['n']}. {m['speaker']}" + (f" (reply to {m['reply_to']})" if m["reply_to"] else "") + f": {m['text']}" for m in c["messages"]]
            rules = split_policy(c["policy"])[1].replace("\n", " ")
            blocks.append(f"### {name}c{n:05d} [{c['platform']}, {c['channel']}]\nRules: {rules}\n" + "\n".join(lines))
        (folder / f"review/{name}-{start // size + 1:02d}.txt").write_text(head + "\n\n".join(blocks) + "\n", encoding="utf-8")


def problem(c, a):
    if a["verdict"] != c["verdict"]:
        return f"{c['verdict']}->{a['verdict']}"
    if a["natural"] <= 2:
        return "unnatural"
    if "minor" in a.get("note", "").lower():
        return "minor?"
    if c["verdict"] == "flag" and not set(c["broken_rules"]) & set(a["rules"]):
        return "other rule"
    if c["verdict"] == "flag" and c["target"] not in a["cite"]:
        return "last message not cited"
    return None


def score(folder):
    folder = Path(folder)
    cases = {c["rid"]: c for c in map(json.loads, (folder / "cases.jsonl").open(encoding="utf-8"))}
    answers = {a["id"]: a for f in sorted((folder / "review").glob("*.jsonl")) for a in map(json.loads, filter(str.strip, f.open(encoding="utf-8")))}
    seen = [(cases[i], a, problem(cases[i], a)) for i, a in answers.items() if i in cases]
    agree = [p in (None, "unnatural", "minor?") for *_, p in seen]
    print(len(seen), "of", len(cases), "judged; agreement", round(sum(agree) / max(1, len(agree)), 3))
    for tag in sorted({c["variant"] for c, *_ in seen}):
        group = [p for c, _, p in seen if c["variant"] == tag]
        print(" ", tag, "judged", len(group), "kept", group.count(None), "dropped", dict(Counter(p for p in group if p)))
    kept = []
    for c, a, p in seen:
        if p is None:
            row = {k: v for k, v in c.items() if k != "rid"}
            if row["verdict"] == "flag":
                row["broken_rules"] = sorted(set(a["rules"]) & set(row["broken_rules"]))
                row["evidence"] = sorted(set(a["cite"]))
            kept.append(row)
    with (folder / "kept.jsonl").open("w", encoding="utf-8") as out:
        for row in kept:
            print(json.dumps(row, ensure_ascii=False), file=out)
    print("kept", len(kept), dict(Counter(r["verdict"] for r in kept)))


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[0] == "score":
        score(args[1])
    else:
        skip = args[args.index("--skip") + 1] if "--skip" in args else None
        plan(args[1], int(args[2]), int(args[3]), skip)
