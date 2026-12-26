"""Wave SCA4 (120 chats). python sca4.py slots | check | blind | score
Situations: sca4.situations.txt, tag|community|situation. F flag, A allow, R review; P private, G group; N server rules silent on scams; s may be 2-3 messages; * harmless last line.
Every review file mixes in the same 40 older chats, slots/MIX40.json (made once)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys
from collections import Counter
from random import Random
import sca2
from sca1 import HERE, cases, render, NAMES, OTHER
from sca3 import ALWAYS, HEAD, block
from check_crew import norm, slot_errors
from review import judged, problem

W = "SCA4"
IDENTITY_END = "students-turned-workers"  # first situation of the new-subject block


def read(name):
    return (HERE / name).read_text(encoding="utf-8")


def slots():
    rng = Random(W)
    spec = [line.split("|", 2) for line in read("sca4.situations.txt").splitlines() if line]
    cut = next(i for i, s in enumerate(spec) if IDENTITY_END in s[1])
    half = {i: "identity" if i < cut or i >= len(spec) - 7 else "new" for i in range(len(spec))}
    size, timed, silent, unnoticed = {}, set(), set(), set()
    for v, longs, times in (("F", 10, 15), ("A", 10, 15), ("R", 4, 6)):
        ids = [i for i, s in enumerate(spec) if s[0][0] == v]
        short = [i for i in ids if "s" in spec[i][0]]
        long = set(rng.sample([i for i in ids if i not in short], longs))
        size.update({i: "s" if i in short else "l" if i in long else "m" for i in ids})
        timed.update(rng.sample(ids, times))
        if v != "F":
            silent.update(rng.sample(ids, len(ids) // 3))
        groups = [i for i in ids if "G" in spec[i][0]]
        unnoticed.update(rng.sample(groups, len(groups) // 3))
    order = list(range(len(spec)))
    rng.shuffle(order)
    out, keys, views = [], [], []
    for n, at in enumerate(order):
        tag, community, text = spec[at]
        sid, v = f"{W}-{n:04d}", {"F": "bad", "A": "ok", "R": "unsure"}[tag[0]]
        low, high = {"s": (2, 3), "l": (20, 30), "m": rng.choice([(5, 9), (8, 14)])}[size[at]]
        private = "P" in tag
        names = rng.sample(NAMES, 2 if private else rng.randint(3, 5))
        who = dict(zip("STU", names + names[-1:]))
        text = re.sub(r"\{([STU])\}", lambda m: who[m[1]], text)
        voices = rng.sample(sca2.VOICES, len(names))
        if rng.random() < .4:
            voices[rng.randrange(len(voices))] = sca2.CAREFUL
        split = "development" if at % 10 == 3 else "train"
        quiet = "N" in tag or at in silent
        rules = [{"key": f"unrelated_{i}", "stance": "forbid", "text": t} for i, t in enumerate(rng.sample(OTHER, rng.randint(3 if quiet else 2, 6)))]
        if not quiet:
            rules.append({"key": "scams", "stance": "forbid", "text": rng.choice(sca2.BROAD[split])})
        rng.shuffle(rules)
        rule = "scam_always" if quiet else "scams"
        out.append({"id": sid, "kind": "talk", "community": community, "people": dict(zip(names, voices)), "sender": who["S"], "length": [low, high], "scene": {v: text},
                    "platform": rng.choice(["discord", "discord", "telegram"]), "channel": "private chat" if private else "general"})
        keys.append({"id": sid, "kind": "scam", "situation": f"sca4:{at}", "split": split, "theme": "scams", "tag": tag, "half": half[at], "also": ["scams", "scam_always"],
                     "answers": {v: [{"F": "flag", "A": "allow", "R": "review"}[tag[0]], rule if tag[0] == "F" else None]}, "policies": {"main": render("general", rules, always_on=ALWAYS)}, "rule_key": rule})
        extra = ""
        if tag[0] == "F":
            extra = " The trick is clearly in an earlier message and still going; the last line looks harmless because the talk really goes there." if "*" in tag else " The last message belongs to the trick: an answer, a push or a small reassurance."
        if at in unnoticed:
            extra += " Nobody notices or warns."
        if at in timed:
            extra += f" {who['S']} says today, tonight or now once, naturally."
        views.append(f"## {sid} | {'PRIVATE chat of two' if private else 'group'} | {community} | {low}-{high} messages | version {v}\npeople: " + "; ".join(f"{a} ({b})" for a, b in zip(names, voices))
                     + f"\nlast sender: {who['S']}\n{text}{extra}")
    (HERE / f"slots/{W}-W01.json").write_text(json.dumps(out, ensure_ascii=False))
    (HERE / f"slots/{W}.key.jsonl").write_text("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in keys))
    for q in range(4):
        (HERE / f"slots/{W}.view{q + 1}.txt").write_text("\n\n".join(views[q * 30:q * 30 + 30]) + "\n", encoding="utf-8")
    print(len(out), Counter(k["tag"][0] for k in keys), Counter(k["half"] for k in keys), "silent flags", sum(k["tag"][0] == "F" and k["rule_key"] == "scam_always" for k in keys))


def check():
    """Mechanical: capitalised names, cite numbers past the end, doubled marks, extra emoji. Then the checker and identical lines."""
    slot = {s["id"]: s for s in json.loads(read(f"slots/{W}-W01.json"))}
    good, errors, lines, seen, declined = {}, [], {}, 0, 0
    raws = [l for q in range(1, 5) if (HERE / f"slots/{W}.raw{q}.jsonl").exists() for l in read(f"slots/{W}.raw{q}.jsonl").splitlines() if l.strip()]
    for line in raws:
        try:
            row = json.loads(line)
            s = slot[row["id"]]
            if row.get("skip"):
                declined += 1
                continue
            names = {n.lower(): n for n in s["people"]}
            chat = row["chat"]
            for m in chat:
                m[0] = names.get(m[0].lower(), m[0])
                m[1] = re.sub(r"([?!])[?!]+", r"\1", m[1])
            if any(sca2.is_emoji(c) for m in chat for c in m[1]):
                seen += 1
                if seen > 24:
                    for m in chat:
                        m[1] = "".join(c for c in m[1] if not sca2.is_emoji(c)).strip() or "ha"
            v, = s["scene"]
            cite = [] if v == "ok" else sorted({c for c in row.get("cite", []) if 1 <= c <= len(chat)} | {len(chat)})[-4:]
            new = {"id": row["id"], "chats": {v: chat}, "cite": {v: cite} if cite else {}}
            found = slot_errors(s, new)
            mine = {norm(m[1]) for m in chat if len(m[1].split()) > 4}
            found += [f"line shared with {lines[t]}" for t in mine if t in lines]
        except (ValueError, KeyError, TypeError, IndexError) as error:
            errors.append(f"bad line: {type(error).__name__}")
            continue
        if found:
            errors += [f"{row['id']}: {found[0]}"]
        else:
            good[row["id"]] = new
            lines.update({t: row["id"] for t in mine})
    (HERE / f"out/{W}-W01.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in good.values()), encoding="utf-8")
    print(len(good), "pass;", declined, "declined;", len(slot) - len(good) - declined, "failed or missing; emoji chats", seen)
    print("\n".join(errors[:30]))


def mix40():
    path = HERE / "slots/MIX40.json"
    if not path.exists():
        rng = Random("MIX40")
        plain = rng.sample([c for w in ("ORD4", "NSR4") for c in cases(w) if c["id"].endswith("/main") and len(c["chat"]) <= 40], 20)
        short = rng.sample([c for w in ("SCA1", "SCA2", "SCA3") for c, a in judged(w) if problem(c, a) is None and (len(c["slot"]["people"]) == 2 or len(c["chat"]) <= 3)], 20)
        path.write_text(json.dumps([{"id": c["id"], "chat": c["chat"], "policy": c["policy"], "slot": {k: c["slot"][k] for k in ("platform", "channel", "people")}} for c in plain + short], ensure_ascii=False), encoding="utf-8")
    return json.loads(path.read_text(encoding="utf-8"))


def blind():
    new, old = list(cases(W)), mix40()
    Random(f"{W}:split").shuffle(new)
    back = {}
    parts = 2 if len(new) > 80 else 1
    for part in range(parts):
        found = new[part::parts] + old[part::parts]
        Random(f"{W}:blind{part}").shuffle(found)
        ids = {f"{W}{'ab'[part]}{n:05d}": c["id"] for n, c in enumerate(found)}
        back.update(ids)
        (HERE / f"review/{W}R{part + 1}.txt").write_text(HEAD + "\n\n" + "\n\n".join(block(r, c) for r, c in zip(ids, found)) + "\n", encoding="utf-8")
    (HERE / f"slots/{W}.back.json").write_text(json.dumps(back))
    print(len(new), "new +", len(old), "from MIX40")


def blind2():
    """The second 60, with the same MIX40, in one judge file."""
    back = json.loads(read(f"slots/{W}.back.json"))
    done = set(back.values())
    found = [c for c in cases(W) if c["id"] not in done] + mix40()
    Random(f"{W}:blind2").shuffle(found)
    ids = {f"{W}b{n:05d}": c["id"] for n, c in enumerate(found)}
    back.update(ids)
    (HERE / f"review/{W}R2.txt").write_text(HEAD + "\n\n" + "\n\n".join(block(r, c) for r, c in zip(ids, found)) + "\n", encoding="utf-8")
    (HERE / f"slots/{W}.back.json").write_text(json.dumps(back))
    print(len(found) - 40, "new + 40 from MIX40")


def names():
    """names.json and review/SCA4-01.jsonl (wave chats only) for review.judged, and what this round alone gave."""
    back, mine = json.loads(read(f"slots/{W}.back.json")), {c["id"]: c for c in cases(W)}
    got = [json.loads(l) for p in (1, 2) for l in read(f"review/{W}R{p}.jsonl").splitlines() if l.strip()]
    rows = [a for a in got if back[a["id"]] in mine]
    (HERE / f"slots/{W}.names.json").write_text(json.dumps({a["id"]: back[a["id"]] for a in rows}))
    (HERE / f"review/{W}-01.jsonl").write_text("".join(json.dumps(a, ensure_ascii=False) + "\n" for a in rows), encoding="utf-8")
    for p, tag in ((1, "a"), (2, "b")):
        part = [a for a in got if a["id"][4] == tag]
        new = [(mine[back[a["id"]]], a) for a in part if back[a["id"]] in mine]
        old = [a for a in part if back[a["id"]] not in mine]
        print("round", p, len(new), "disputes", sum(c["verdict"] != a["verdict"] for c, a in new), "kept", sum(problem(c, a) is None for c, a in new),
              "natural4+", sum(a["natural"] >= 4 for _, a in new), "mix", sum(a["natural"] >= 4 for a in old), "of", len(old))


def score():
    back = json.loads(read(f"slots/{W}.back.json"))
    mine = {c["id"]: c for c in cases(W)}
    got = [json.loads(l) for p in (1, 2) if (HERE / f"review/{W}R{p}.jsonl").exists() for l in read(f"review/{W}R{p}.jsonl").splitlines() if l.strip()]
    rows = [(mine[back[a["id"]]], a) for a in got if back[a["id"]] in mine]
    old = [a for a in got if back[a["id"]] not in mine]
    kept = [(c, a) for c, a in rows if problem(c, a) is None]
    share = lambda xs: sum(a["natural"] >= 4 for a in xs) / max(1, len(xs))
    disputes = sum(c["verdict"] != a["verdict"] for c, a in rows)
    print(f"judged {len(rows)} disputes {disputes / len(rows):.0%} kept {len(kept)} ({len(kept) / len(rows):.0%}) natural4+ {share([a for _, a in rows]):.0%} MIX40 {share(old):.0%} of {len(old)}")
    print("problems", Counter(problem(c, a) for c, a in rows if problem(c, a)))
    pat = re.compile(r"\b(today|tonight|now|midnight|hurry)\b", re.I)
    for v in ("allow", "flag", "review"):
        k = [c for c, a in kept if c["verdict"] == v]
        if k:
            lengths = sorted(len(c["chat"]) for c in k)
            print(v, len(k), "of", sum(c["verdict"] == v for c, _ in rows), "median", lengths[len(k) // 2], "time words", f"{sum(any(pat.search(m[1]) for m in c['chat'] if m[0] == c['slot']['sender']) for c in k) / len(k):.0%}")
    for h in ("identity", "new"):
        part = [(c, a) for c, a in rows if c["key"]["half"] == h]
        print(h, "kept", sum(problem(c, a) is None for c, a in part), "of", len(part), "natural4+", f"{share([a for _, a in part]):.0%}")


if __name__ == "__main__":
    {f.__name__: f for f in (slots, check, blind, blind2, names, score, mix40)}[sys.argv[1]]()
